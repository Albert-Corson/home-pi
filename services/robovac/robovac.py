#!/usr/bin/env python3
"""Web control page for a Roborock vacuum, hosted on the Pi.

Talks to the robot with python-roborock: local TCP (port 58867) when the robot
is reachable on the LAN, Roborock MQTT cloud otherwise. The Roborock account is
only needed once, to fetch the device key; the session is kept in STATE_DIR.

  GET  /                     the page (index.html)
  GET  /api/state            everything the page shows, refreshed in background
  GET  /api/map.png          last rendered map
  POST /api/...              commands (see ROUTES at the bottom)
"""

import asyncio
import io
import json
import logging
import os
import pathlib
import time
from typing import Any

from aiohttp import web
from PIL import Image

from roborock.data import HomeDataSchedule, UserData
from roborock.devices.cache import CacheData
from roborock.devices.device_manager import UserParams, create_device_manager
from roborock.devices.file_cache import FileCache
from roborock.devices.traits.v1.consumeable import ConsumableAttribute
from roborock.exceptions import RoborockException
from roborock.map.map_parser import MapParserConfig
from roborock.web_api import RoborockApiClient
from vacuum_map_parser_base.config.drawable import Drawable

PORT = int(os.environ.get("ROBOVAC_PORT", "8082"))
STATE_DIR = pathlib.Path(os.environ.get("ROBOVAC_STATE_DIR", "~/.robovac")).expanduser()
STATIC_DIR = pathlib.Path(__file__).resolve().parent
AUTH_FILE = STATE_DIR / "auth.json"
CACHE_FILE = STATE_DIR / "cache.json"

STATUS_EVERY_ACTIVE = 2     # seconds, while cleaning/returning
STATUS_EVERY_IDLE = 5
SLOW_EVERY = 60             # consumables, settings, network
MAP_EVERY_ACTIVE = 5
MAP_EVERY_IDLE = 120
SUMMARY_EVERY = 600
# Nobody has the page (or the home page card) open: poll rarely. Saves the Pi's CPU and
# the Wi-Fi/Bluetooth chip's airtime; the first page request wakes the polling up.
WATCHED_FOR = 60            # seconds after the last /api/state
STATUS_EVERY_UNWATCHED = 60
MAP_EVERY_UNWATCHED = 1800

# Roborock recommended lifetimes, in hours of work (same as the app)
CONSUMABLE_LIFE_H = {
    "main_brush_work_time": 300,
    "side_brush_work_time": 200,
    "filter_work_time": 150,
    "sensor_dirty_time": 30,
    "strainer_work_times": 150,
    "cleaning_brush_work_times": 300,
    "dust_collection_work_times": 600,
}

MAP_DRAWABLES = [
    Drawable.CHARGER,
    Drawable.PATH,
    Drawable.GOTO_PATH,
    Drawable.PREDICTED_PATH,
    Drawable.VACUUM_POSITION,
    Drawable.NO_GO_AREAS,
    Drawable.NO_MOPPING_AREAS,
    Drawable.NO_CARPET_AREAS,
    Drawable.VIRTUAL_WALLS,
    Drawable.ZONES,
    Drawable.OBSTACLES,
]

log = logging.getLogger("robovac")


def new_cache() -> FileCache:
    """Device cache stored as JSON: the default pickle chokes on objects the
    library keeps in it (closures of the RPC channel)."""
    return FileCache(
        CACHE_FILE,
        serialize_fn=lambda v: json.dumps(v.as_dict(), default=_cache_default).encode(),
        deserialize_fn=_load_cache,
    )


def _load_cache(raw: bytes) -> CacheData:
    try:
        return CacheData.from_dict(json.loads(raw))
    except Exception:  # noqa: BLE001  (empty or corrupt file: start fresh)
        log.warning("device cache unreadable, starting from scratch")
        return CacheData()


def _cache_default(o: Any) -> Any:
    if hasattr(o, "as_dict"):
        return o.as_dict()
    if hasattr(o, "value"):
        return o.value
    if callable(o):
        return None
    return vars(o) if hasattr(o, "__dict__") else str(o)


def jsonable(obj: Any) -> Any:
    """Make library objects (enums, dataclasses, bytes, times) JSON friendly."""
    return json.loads(json.dumps(obj, default=_default))


def _default(o: Any) -> Any:
    if hasattr(o, "as_dict"):
        return o.as_dict()
    if hasattr(o, "name") and hasattr(o, "value"):  # enums
        return o.name
    if isinstance(o, bytes):
        return None
    if hasattr(o, "isoformat"):
        return o.isoformat()
    return str(o)


def enum_name(v: Any) -> Any:
    return v.name if hasattr(v, "name") and hasattr(v, "value") else v


class Robot:
    """Owns the Roborock session, the device and the cached state."""

    def __init__(self) -> None:
        self.email: str | None = None
        self.user_data: UserData | None = None
        self.pending_login: RoborockApiClient | None = None
        self.cache = new_cache()
        self.manager = None
        self.device = None
        self.props = None
        self.auth_problem: str | None = None
        self.last_error: str | None = None
        self.connecting = False

        self.status: dict = {}
        self.status_raw: dict = {}
        self.status_at = 0.0
        self.slow: dict = {}
        self.slow_at = 0.0
        self.summary: dict = {}
        self.summary_at = 0.0
        self.records: dict[int, dict] = {}
        self.map_png: bytes | None = None
        self.map_meta: dict = {}
        self.map_at = 0.0
        self.map_version = 0
        self.options: dict = {}
        self.supported: dict[str, bool] = {}
        self.events: list[dict] = []
        self._map_wanted = asyncio.Event()
        self._wake = asyncio.Event()
        self.viewed_at = 0.0
        self._poll_task: asyncio.Task | None = None
        self._map_task: asyncio.Task | None = None
        self._lock = asyncio.Lock()
        self._rc_seq = 0

    # ---------- auth ----------

    def load_auth(self) -> None:
        if AUTH_FILE.is_file():
            data = json.loads(AUTH_FILE.read_text())
            self.email = data["email"]
            self.user_data = UserData.from_dict(data["user_data"])

    def save_auth(self) -> None:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        AUTH_FILE.write_text(json.dumps({"email": self.email, "user_data": self.user_data.as_dict()}, default=vars))
        os.chmod(AUTH_FILE, 0o600)

    async def request_code(self, email: str) -> None:
        client = RoborockApiClient(email)
        await client.request_code_v4()
        self.pending_login = client
        self.email = email

    async def submit_code(self, code: str) -> None:
        if self.pending_login is None:
            raise RoborockException("Request a code first")
        self.user_data = await self.pending_login.code_login_v4(code.strip())
        self.pending_login = None
        self.auth_problem = None
        self.save_auth()
        await self.start()

    async def logout(self) -> None:
        await self.stop()
        self.user_data = None
        self.device = self.props = None
        AUTH_FILE.unlink(missing_ok=True)
        CACHE_FILE.unlink(missing_ok=True)
        self.cache = new_cache()
        self.status = self.slow = self.summary = self.map_meta = {}
        self.map_png = None

    def web_client(self) -> RoborockApiClient:
        return RoborockApiClient(self.email)

    # ---------- lifecycle ----------

    async def start(self) -> None:
        if self.user_data is None or self.connecting:
            return
        self.connecting = True
        try:
            await self.stop()
            self.manager = await create_device_manager(
                UserParams(username=self.email, user_data=self.user_data),
                cache=self.cache,
                map_parser_config=MapParserConfig(drawables=MAP_DRAWABLES, map_scale=4, show_background=False),
                mqtt_session_unauthorized_hook=self._on_unauthorized,
            )
            devices = await self.manager.get_devices()
            vacs = [d for d in devices if d.v1_properties is not None]
            if not vacs:
                names = ", ".join(f"{d.name} ({d.product.model})" for d in devices) or "none"
                self.last_error = f"No compatible vacuum (V1 protocol) found. Devices: {names}"
                return
            self.device = vacs[0]
            self.props = self.device.v1_properties
            for _ in range(30):
                if self.device.is_connected:
                    break
                await asyncio.sleep(0.5)
            await self.flush_cache()
            self.options = {}
            self.add_event("info", f"Connected to {self.device.name}")
            self._poll_task = asyncio.create_task(self._poll_loop())
            self._map_task = asyncio.create_task(self._map_loop())
        except Exception as e:  # noqa: BLE001
            self.last_error = f"Can't connect: {e}"
            log.exception("start failed")
        finally:
            self.connecting = False

    async def stop(self) -> None:
        for t in (self._poll_task, self._map_task):
            if t:
                t.cancel()
        self._poll_task = self._map_task = None
        if self.manager:
            try:
                await self.flush_cache()
                await self.manager.close()
            except Exception:  # noqa: BLE001
                log.exception("close failed")
            self.manager = None

    async def flush_cache(self) -> None:
        """Persist the device cache (home data, device key, maps). Never fatal."""
        try:
            await self.cache.flush()
        except Exception as e:  # noqa: BLE001
            log.warning("cache flush failed: %s", e)

    def _on_unauthorized(self) -> None:
        self.auth_problem = "The Roborock session expired or was rejected: sign in again."
        log.warning(self.auth_problem)

    def add_event(self, level: str, msg: str) -> None:
        self.events.append({"t": time.time(), "level": level, "msg": msg})
        del self.events[:-60]
        getattr(log, "warning" if level == "error" else "info")(msg)

    # ---------- polling ----------

    def _active(self) -> bool:
        s = self.status
        incl = s.get("in_cleaning")
        return bool((incl and incl != "complete") or s.get("in_returning")) or s.get("state") in (
            "cleaning", "returning_home", "spot_cleaning", "segment_cleaning", "zoned_cleaning",
            "going_to_target", "remote_control_active", "mapping",
        )

    def _watched(self) -> bool:
        return time.monotonic() - self.viewed_at < WATCHED_FOR

    def viewed(self) -> None:
        """A page asked for the state: poll at full speed again, now if it was idle."""
        if not self._watched():
            self._wake.set()
            self._map_wanted.set()
        self.viewed_at = time.monotonic()

    def _status_every(self) -> float:
        if self._active():
            return STATUS_EVERY_ACTIVE
        return STATUS_EVERY_IDLE if self._watched() else STATUS_EVERY_UNWATCHED

    async def _poll_loop(self) -> None:
        prev_state = None
        while True:
            try:
                await self.refresh_status()
                # The mode lists are cached_property on the trait: only read them
                # once connect() has loaded the device features.
                if not self.options and self.device.is_connected:
                    self._compute_options()
                st = self.status.get("state")
                if prev_state and st != prev_state:
                    self.add_event("info", f"State: {self.status.get('state_label', st)}")
                    self._map_wanted.set()
                prev_state = st
                now = time.time()
                if now - self.slow_at > SLOW_EVERY:
                    await self.refresh_slow()
                if now - self.summary_at > SUMMARY_EVERY:
                    await self.refresh_summary()
                self.last_error = None
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                self.last_error = f"Robot unreachable: {e}"
                log.warning("poll failed: %s", e)
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), self._status_every())
            except TimeoutError:
                pass

    async def _map_loop(self) -> None:
        while True:
            try:
                await self.refresh_map()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                log.warning("map refresh failed: %s", e)
            self._map_wanted.clear()
            try:
                await asyncio.wait_for(self._map_wanted.wait(), MAP_EVERY_ACTIVE if self._active() else
                                       MAP_EVERY_IDLE if self._watched() else MAP_EVERY_UNWATCHED)
            except TimeoutError:
                pass

    async def refresh_status(self) -> None:
        st = self.props.status
        await st.refresh()
        raw = jsonable(st.as_dict())
        self.status_raw = raw
        state = enum_name(st.state)
        err = enum_name(st.error_code)
        dock_err = enum_name(st.dock_error_status)
        # Mode names read cached_property lists that need the device features
        # (loaded by connect()); reading them earlier would freeze wrong lists.
        ready = self.device.is_connected
        names = {
            "fan_name": st.fan_speed_name, "water_name": st.water_mode_name,
            "mop_name": st.mop_route_name, "cleaning_mode": st.current_cleaning_mode_name,
        } if ready else {}
        # is_battery_charging is False once full even on the dock; the app says
        # "charging" as long as the robot sits on the charger.
        names["charging"] = state in ("charging", "charging_complete") or enum_name(st.charge_status) == "charging"
        self.status = {
            "state": state,
            "state_label": STATE_LABELS.get(state, state),
            "battery": st.battery,
            "clean_time": st.clean_time,
            "clean_area_m2": st.square_meter_clean_area,
            "clean_percent": st.clean_percent,
            "error": err if err not in (None, "none") else None,
            "error_label": ERROR_LABELS.get(err, err) if err not in (None, "none") else None,
            "dock_error": dock_err if dock_err not in (None, "ok", "none") else None,
            "fan_power": st.fan_power,
            "water_box_mode": st.water_box_mode,
            "mop_mode": st.mop_mode,
            **names,
            "in_cleaning": enum_name(st.in_cleaning),
            "in_returning": st.in_returning,
            "water_box_attached": st.water_box_status,
            "mop_attached": st.water_box_carriage_status,
            "water_shortage": st.water_shortage_status,
            "dnd_enabled": st.dnd_enabled,
            "current_map": st.current_map,
            "dock_type": enum_name(st.dock_type),
            "is_locating": st.is_locating,
            "lock_status": st.lock_status,
            "charge_status": enum_name(st.charge_status),
            "avoid_count": st.avoid_count,
            "rss": st.rss,
        }
        self.status_at = time.time()

    async def _try(self, key: str, coro) -> Any:
        """Run a getter; remember if the robot does not support it."""
        if self.supported.get(key) is False:
            return None
        try:
            res = await coro
            self.supported[key] = True
            return res
        except Exception as e:  # noqa: BLE001
            msg = str(e).lower()
            if "unknown" in msg or "not support" in msg or "-32601" in msg or "invalid" in msg:
                self.supported[key] = False
            log.debug("%s failed: %s", key, e)
            return None

    async def refresh_slow(self) -> None:
        p = self.props
        out: dict = {}
        if await self._try("consumables", p.consumables.refresh()) is not None or self.supported.get("consumables"):
            out["consumables"] = self._consumables()
        if await self._try("dnd", p.dnd.refresh()) is not None or self.supported.get("dnd"):
            d = p.dnd
            out["dnd"] = {"enabled": d.enabled, "start": f"{d.start_hour:02d}:{d.start_minute:02d}",
                          "end": f"{d.end_hour:02d}:{d.end_minute:02d}"} if d.start_hour is not None else None
        if await self._try("volume", p.sound_volume.refresh()) is not None or self.supported.get("volume"):
            out["volume"] = p.sound_volume.volume
        for name in ("child_lock", "led_status", "flow_led_status", "dust_collection_mode"):
            trait = getattr(p, name, None)
            if trait is not None and (await self._try(name, trait.refresh()) is not None or self.supported.get(name)):
                out[name] = jsonable(trait.as_dict())
        if await self._try("network", p.network_info.refresh()) is not None or self.supported.get("network"):
            out["network"] = jsonable(p.network_info.as_dict())
        for key, cmd in (("carpet_mode", "get_carpet_mode"), ("collision_avoid", "get_collision_avoid_status"),
                         ("carpet_clean_mode", "get_carpet_clean_mode"), ("timezone", "get_timezone"),
                         ("serial", "get_serial_number"), ("fw_features", "get_fw_features")):
            res = await self._try(key, p.command.send(cmd))
            if res is not None:
                out[key] = res[0] if isinstance(res, list) and len(res) == 1 else res
        try:
            await p.maps.refresh()
            out["maps"] = [{"flag": m.map_flag, "name": m.name or f"Map {m.map_flag + 1}"} for m in p.maps.map_info or []]
        except Exception as e:  # noqa: BLE001
            log.debug("maps failed: %s", e)
        try:
            await p.rooms.refresh()
            out["rooms"] = [{"id": r.segment_id, "name": r.name} for r in p.rooms.rooms or []]
        except Exception as e:  # noqa: BLE001
            log.debug("rooms failed: %s", e)
        out["features"] = sorted(k for k, v in jsonable(p.device_features.as_dict()).items() if v is True)
        self.slow = out
        self.slow_at = time.time()
        await self.flush_cache()

    def _consumables(self) -> list[dict]:
        c = jsonable(self.props.consumables.as_dict())
        out = []
        for key, life_h in CONSUMABLE_LIFE_H.items():
            v = c.get(key) if key in c else c.get(_camel(key))
            if v is None:
                continue
            if key.endswith("_times"):  # counted in uses, not seconds
                left = max(0, 100 - round(v * 100 / life_h))
                out.append({"key": key, "label": CONSUMABLE_LABELS.get(key, key), "used": v, "unit": "uses",
                            "life": life_h, "percent": left, "resettable": key in _RESETTABLE})
            else:
                used_h = v / 3600
                out.append({"key": key, "label": CONSUMABLE_LABELS.get(key, key), "used": round(used_h, 1),
                            "unit": "h", "life": life_h, "percent": max(0, round(100 - used_h * 100 / life_h)),
                            "left_h": max(0, round(life_h - used_h)), "resettable": key in _RESETTABLE})
        return out

    async def refresh_summary(self) -> None:
        cs = self.props.clean_summary
        await cs.refresh()
        self.summary = {
            "total_time_h": round((cs.clean_time or 0) / 3600, 1),
            "total_area_m2": round((cs.clean_area or 0) / 1_000_000, 1),
            "count": cs.clean_count,
            "dust_collection_count": getattr(cs, "dust_collection_count", None),
            "record_ids": sorted(cs.records or [], reverse=True)[:20],
        }
        for rid in self.summary["record_ids"][:12]:
            if rid in self.records:
                continue
            try:
                r = await cs.get_clean_record(rid)
                d = jsonable(r.as_dict())
                self.records[rid] = {
                    "id": rid,
                    "begin": r.begin,
                    "end": r.end,
                    "duration_min": round((r.duration or 0) / 60),
                    "area_m2": round((r.area or 0) / 1_000_000, 1),
                    "complete": d.get("complete"),
                    "start_type": d.get("startType", d.get("start_type")),
                    "clean_type": d.get("cleanType", d.get("clean_type")),
                    "finish_reason": d.get("finishReason", d.get("finish_reason")),
                    "avoid_count": r.avoid_count,
                }
            except Exception as e:  # noqa: BLE001
                log.debug("record %s failed: %s", rid, e)
        self.summary_at = time.time()

    async def refresh_map(self) -> None:
        mc = self.props.map_content
        await mc.refresh()
        if not mc.image_content or not mc.map_data:
            return
        md = mc.map_data
        room_names = {r["id"]: r["name"] for r in self.slow.get("rooms", [])}
        rooms = []
        for num, room in (md.rooms or {}).items():
            rooms.append({
                "id": num, "name": room_names.get(num) or room.name or f"Room {num}",
                "x0": room.x0, "y0": room.y0, "x1": room.x1, "y1": room.y1,
                "px": room.pos_x, "py": room.pos_y,
            })
        vp = md.vacuum_position
        ch = md.charger
        png, (w, h), (dx, dy) = await asyncio.to_thread(crop_map, mc.image_content)
        calibration = [
            {"vacuum": p["vacuum"], "map": {"x": p["map"]["x"] - dx, "y": p["map"]["y"] - dy}}
            for p in md.calibration() or []
        ]
        self.map_png = png
        self.map_meta = {
            "width": w, "height": h,
            "calibration": calibration,
            "rooms": rooms,
            "vacuum": {"x": vp.x, "y": vp.y, "a": vp.a} if vp else None,
            "charger": {"x": ch.x, "y": ch.y} if ch else None,
            "zones": [[z.x0, z.y0, z.x1, z.y1] for z in md.zones or []],
            "no_go": [[a.x0, a.y0, a.x1, a.y1, a.x2, a.y2, a.x3, a.y3] for a in md.no_go_areas or []],
            "walls": [[wl.x0, wl.y0, wl.x1, wl.y1] for wl in md.walls or []],
            "goto": _point(md.goto),
            "obstacles": len(md.obstacles or []),
        }
        self.map_at = time.time()
        self.map_version += 1

    def _compute_options(self) -> None:
        st = self.props.status
        def opts(lst):
            return [{"code": m.code, "name": m.value} for m in lst]
        self.options = {
            "fan": opts(st.fan_speed_options),
            "water": opts(st.water_mode_options),
            "mop": [{"code": r.code, "name": r.display_name} for r in st.mop_route_options],
            "cleaning_modes": [m.value for m in st.cleaning_mode_options],
        }

    # ---------- commands ----------

    async def send(self, cmd: str, params: Any = None) -> Any:
        if self.props is None:
            raise RoborockException("Robot not connected")
        async with self._lock:
            res = await self.props.command.send(cmd, params)
        log.info("cmd %s %s -> %s", cmd, params, res)
        return res

    async def after_command(self) -> None:
        await asyncio.sleep(0.8)
        try:
            await self.refresh_status()
        except Exception:  # noqa: BLE001
            pass
        self._map_wanted.set()

    def snapshot(self) -> dict:
        dev = None
        if self.device:
            dev = {
                "name": self.device.name,
                "model": self.device.product.model,
                "product": getattr(self.device.product, "name", None),
                "duid": self.device.duid,
                "fw": getattr(self.device.device_info, "fv", None),
                "connected": self.device.is_connected,
                "local": self.device.is_local_connected,
            }
        return {
            "logged_in": self.user_data is not None,
            "email": self.email,
            "awaiting_code": self.pending_login is not None,
            "auth_problem": self.auth_problem,
            "connecting": self.connecting,
            "error": self.last_error,
            "device": dev,
            "status": self.status,
            "status_age": round(time.time() - self.status_at, 1) if self.status_at else None,
            "options": self.options,
            "settings": self.slow,
            "summary": self.summary,
            "records": [self.records[i] for i in self.summary.get("record_ids", []) if i in self.records],
            "map": {**self.map_meta, "version": self.map_version,
                    "age": round(time.time() - self.map_at, 1) if self.map_at else None},
            "events": self.events[-30:],
        }


def crop_map(png: bytes) -> tuple[bytes, tuple[int, int], tuple[int, int]]:
    """Crop the rendered map to the floor plan (the background is transparent).

    Returns the new PNG, its size and the (left, top) offset to subtract from
    image coordinates.
    """
    img = Image.open(io.BytesIO(png)).convert("RGBA")
    box = img.getchannel("A").getbbox()
    if not box:
        return png, img.size, (0, 0)
    margin = 24
    left, top = max(0, box[0] - margin), max(0, box[1] - margin)
    right, bottom = min(img.width, box[2] + margin), min(img.height, box[3] + margin)
    out = io.BytesIO()
    img.crop((left, top, right, bottom)).save(out, format="PNG", optimize=False)
    return out.getvalue(), (right - left, bottom - top), (left, top)


def _point(p: Any) -> dict | None:
    if isinstance(p, list):
        p = p[0] if p else None
    return {"x": p.x, "y": p.y} if p is not None and hasattr(p, "x") else None


def _camel(s: str) -> str:
    a, *rest = s.split("_")
    return a + "".join(x.title() for x in rest)


_RESETTABLE = {a.value for a in ConsumableAttribute}

STATE_LABELS = {
    "starting": "Starting", "charger_disconnected": "Off the dock", "idle": "Idle",
    "remote_control_active": "Remote control", "cleaning": "Cleaning", "returning_home": "Returning to dock",
    "manual_mode": "Manual mode", "charging": "Charging", "charging_problem": "Charging problem",
    "paused": "Paused", "spot_cleaning": "Spot cleaning", "error": "Error",
    "shutting_down": "Shutting down", "updating": "Updating", "docking": "Docking",
    "going_to_target": "Going to target", "zoned_cleaning": "Zone cleaning",
    "segment_cleaning": "Room cleaning", "emptying_the_bin": "Emptying the bin",
    "washing_the_mop": "Washing the mop", "going_to_wash_the_mop": "Going to wash the mop",
    "charging_complete": "Charged", "device_offline": "Offline", "locked": "Locked",
    "air_drying_stopping": "Drying finished", "mapping": "Mapping", "sleeping": "Sleeping",
    "unknown": "Unknown",
}
ERROR_LABELS = {
    "lidar_blocked": "Laser sensor blocked", "bumper_stuck": "Bumper stuck", "wheels_suspended": "Wheels suspended",
    "cliff_sensor_error": "Cliff sensor dirty", "main_brush_jammed": "Main brush jammed",
    "side_brush_jammed": "Side brush jammed", "wheels_jammed": "Wheels jammed", "robot_trapped": "Robot trapped",
    "no_dustbin": "Dustbin missing", "low_battery": "Low battery", "charging_error": "Charging error",
    "battery_error": "Battery error", "wall_sensor_dirty": "Wall sensor dirty", "robot_tilted": "Robot tilted",
    "side_brush_error": "Side brush error", "fan_error": "Fan error", "dock": "Dock error",
    "optical_flow_sensor_dirt": "Optical sensor dirty", "vertical_bumper_pressed": "Front bumper pressed",
    "dock_locator_error": "Dock not found", "return_to_dock_fail": "Couldn't return to dock",
    "nogo_zone_detected": "No-go zone detected", "camera_error": "Camera error", "wall_sensor_error": "Wall sensor error",
    "vibrarise_jammed": "Mop jammed", "robot_on_carpet": "Robot on a carpet", "filter_blocked": "Filter clogged",
    "invisible_wall_detected": "Virtual wall detected", "cannot_cross_carpet": "Can't cross the carpet",
    "internal_error": "Internal error", "clean_tank_empty": "Water tank empty", "mopping_roller_jammed": "Roller jammed",
    "strainer_error": "Dock filter error", "water_carriage_drop": "Mop mount fell off",
}
CONSUMABLE_LABELS = {
    "main_brush_work_time": "Main brush", "side_brush_work_time": "Side brush",
    "filter_work_time": "Filter", "sensor_dirty_time": "Sensors (cleaning)",
    "strainer_work_times": "Dock filter", "cleaning_brush_work_times": "Dock brush",
    "dust_collection_work_times": "Dust bag",
}

# ---------- HTTP ----------

robot = Robot()
routes = web.RouteTableDef()


def ok(**extra) -> web.Response:
    return web.json_response({"ok": True, **extra})


def fail(msg: str, status: int = 400) -> web.Response:
    return web.json_response({"ok": False, "error": msg}, status=status)


@web.middleware
async def errors(request: web.Request, handler):
    try:
        return await handler(request)
    except web.HTTPException:
        raise
    except RoborockException as e:
        robot.add_event("error", f"{request.path}: {e}")
        return fail(str(e) or type(e).__name__)
    except Exception as e:  # noqa: BLE001
        log.exception("handler failed")
        robot.add_event("error", f"{request.path}: {e}")
        return fail(f"{type(e).__name__}: {e}", 500)


async def body(request: web.Request) -> dict:
    try:
        return await request.json()
    except Exception:  # noqa: BLE001
        return {}


@routes.get("/")
async def index(_):
    return web.FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@routes.get("/api/state")
async def state(_):
    robot.viewed()
    return web.json_response(robot.snapshot())


@routes.get("/api/map.png")
async def map_png(_):
    if not robot.map_png:
        raise web.HTTPNotFound()
    return web.Response(body=robot.map_png, content_type="image/png", headers={"Cache-Control": "no-store"})


@routes.post("/api/map/refresh")
async def map_refresh(_):
    await robot.refresh_map()
    return ok()


# --- login ---

@routes.post("/api/login/request")
async def login_request(request):
    email = (await body(request)).get("email", "").strip()
    if "@" not in email:
        return fail("Invalid email address")
    await robot.request_code(email)
    return ok()


@routes.post("/api/login/code")
async def login_code(request):
    await robot.submit_code(str((await body(request)).get("code", "")))
    return ok()


@routes.post("/api/logout")
async def logout(_):
    await robot.logout()
    return ok()


@routes.post("/api/reconnect")
async def reconnect(_):
    asyncio.create_task(robot.start())
    return ok()


# --- basic actions ---

SIMPLE = {
    "start": "app_start", "pause": "app_pause", "stop": "app_stop", "dock": "app_charge",
    "spot": "app_spot", "locate": "find_me", "collect_dust": "app_start_collect_dust",
    "stop_collect_dust": "app_stop_collect_dust", "wash_mop": "app_start_wash", "stop_wash": "app_stop_wash",
    "resume_segment": "resume_segment_clean", "resume_zone": "resume_zoned_clean",
}


@routes.post("/api/action/{name}")
async def action(request):
    name = request.match_info["name"]
    if name == "resume":
        st = robot.status.get("in_cleaning")
        cmd = {"segment_clean_not_complete": "resume_segment_clean",
               "zone_clean_not_complete": "resume_zoned_clean"}.get(str(st), "app_start")
    elif name in SIMPLE:
        cmd = SIMPLE[name]
    else:
        return fail("Unknown action", 404)
    res = await robot.send(cmd)
    robot.add_event("info", f"Command: {name}")
    asyncio.create_task(robot.after_command())
    return ok(result=res)


@routes.post("/api/resolve_error")
async def resolve_error(_):
    await robot.props.status.resolve_error()
    return ok()


@routes.post("/api/clean/rooms")
async def clean_rooms(request):
    b = await body(request)
    segs = [int(s) for s in b.get("segments", [])]
    repeat = max(1, min(3, int(b.get("repeat", 1))))
    if not segs:
        return fail("No room selected")
    try:
        res = await robot.send("app_segment_clean", [{"segments": segs, "repeat": repeat}])
    except RoborockException:
        res = await robot.send("app_segment_clean", segs)  # older firmware: plain list
    names = {r["id"]: r["name"] for r in robot.slow.get("rooms", [])}
    robot.add_event("info", "Cleaning: " + ", ".join(names.get(s, str(s)) for s in segs) + f" ×{repeat}")
    asyncio.create_task(robot.after_command())
    return ok(result=res)


@routes.post("/api/clean/zones")
async def clean_zones(request):
    b = await body(request)
    repeat = max(1, min(3, int(b.get("repeat", 1))))
    zones = []
    for z in b.get("zones", [])[:5]:
        x0, y0, x1, y1 = (int(v) for v in z)
        zones.append([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1), repeat])
    if not zones:
        return fail("No zone")
    res = await robot.send("app_zoned_clean", zones)
    robot.add_event("info", f"Cleaning {len(zones)} zone(s) ×{repeat}")
    asyncio.create_task(robot.after_command())
    return ok(result=res)


@routes.post("/api/goto")
async def goto(request):
    b = await body(request)
    res = await robot.send("app_goto_target", [int(b["x"]), int(b["y"])])
    robot.add_event("info", f"Go to ({int(b['x'])}, {int(b['y'])})")
    asyncio.create_task(robot.after_command())
    return ok(result=res)


# --- cleaning settings ---

@routes.post("/api/set/{what}")
async def set_value(request):
    what = request.match_info["what"]
    b = await body(request)
    v = b.get("value")
    if what == "fan":
        await robot.send("set_custom_mode", [int(v)])
    elif what == "water":
        await robot.send("set_water_box_custom_mode", [int(v)])
    elif what == "mop":
        await robot.send("set_mop_mode", [int(v)])
    elif what == "cleaning_mode":
        await robot.props.status.set_cleaning_mode(str(v))
    elif what == "volume":
        await robot.props.sound_volume.set_volume(max(0, min(100, int(v))))
    elif what == "map":
        await robot.props.maps.set_current_map(int(v))
        robot.slow_at = 0
    elif what == "child_lock":
        t = robot.props.child_lock
        await (t.enable() if v else t.disable())
    elif what in ("led_status", "flow_led_status"):
        t = getattr(robot.props, what)
        await (t.enable() if v else t.disable())
    elif what == "dnd":
        d = robot.props.dnd
        if b.get("start") and b.get("end"):
            sh, sm = (int(x) for x in b["start"].split(":"))
            eh, em = (int(x) for x in b["end"].split(":"))
            d.start_hour, d.start_minute, d.end_hour, d.end_minute = sh, sm, eh, em
        await (d.enable() if v else d.disable())
    elif what == "carpet_boost":
        cur = robot.slow.get("carpet_mode") or {}
        cur = dict(cur) if isinstance(cur, dict) else {}
        cur.setdefault("current_high", 500)
        cur.setdefault("current_integral", 450)
        cur.setdefault("current_low", 400)
        cur.setdefault("stall_time", 10)
        cur["enable"] = 1 if v else 0
        await robot.send("set_carpet_mode", [cur])
    elif what == "collision_avoid":
        await robot.send("set_collision_avoid_status", {"status": 1 if v else 0})
    else:
        return fail("Unknown setting", 404)
    robot.add_event("info", f"Setting {what} → {v}")
    robot.slow_at = 0 if what not in ("fan", "water", "mop", "cleaning_mode") else robot.slow_at
    asyncio.create_task(robot.after_command())
    return ok()


@routes.post("/api/consumable/reset")
async def consumable_reset(request):
    key = (await body(request)).get("key")
    await robot.props.consumables.reset_consumable(ConsumableAttribute.from_str(key))
    robot.add_event("info", f"Consumable reset: {CONSUMABLE_LABELS.get(key, key)}")
    robot.slow_at = 0
    return ok()


# --- remote control ---

@routes.post("/api/rc/{what}")
async def rc(request):
    what = request.match_info["what"]
    if what == "start":
        await robot.send("app_rc_start")
    elif what == "end":
        await robot.send("app_rc_end")
    elif what == "move":
        b = await body(request)
        robot._rc_seq += 1
        await robot.send("app_rc_move", [{
            "omega": round(float(b.get("omega", 0)), 2),
            "velocity": round(float(b.get("velocity", 0)), 2),
            "duration": int(b.get("duration", 1000)),
            "seqnum": robot._rc_seq,
        }])
    else:
        return fail("?", 404)
    return ok()


# --- cloud: schedules, routines, firmware ---

@routes.get("/api/schedules")
async def schedules(_):
    jobs = await robot.web_client().get_schedules(robot.user_data, robot.device.duid)
    return ok(schedules=[j.as_dict() for j in jobs])


@routes.post("/api/schedules/toggle")
async def schedule_toggle(request):
    b = await body(request)
    client = robot.web_client()
    jobs = await client.get_schedules(robot.user_data, robot.device.duid)
    job = next((j for j in jobs if j.id == int(b["id"])), None)
    if job is None:
        return fail("Schedule not found", 404)
    job.enabled = bool(b["enabled"])
    await client.update_job(robot.user_data, robot.device.duid, HomeDataSchedule.from_dict(job.as_dict()))
    robot.add_event("info", f"Schedule {job.id} {'enabled' if job.enabled else 'disabled'}")
    return ok()


@routes.get("/api/routines")
async def routines(_):
    rs = await robot.props.routines.get_routines()
    return ok(routines=[{"id": r.id, "name": r.name, "enabled": getattr(r, "enabled", None)} for r in rs])


@routes.post("/api/routines/run")
async def routine_run(request):
    rid = int((await body(request))["id"])
    await robot.props.routines.execute_routine(rid)
    robot.add_event("info", f"Routine {rid} started")
    asyncio.create_task(robot.after_command())
    return ok()


@routes.get("/api/firmware")
async def firmware(_):
    info = await robot.web_client().get_firmware_info(robot.user_data, robot.device.duid)
    return ok(firmware=jsonable(info.as_dict() if hasattr(info, "as_dict") else info))


# --- advanced ---

@routes.post("/api/raw")
async def raw(request):
    b = await body(request)
    cmd = str(b.get("cmd", "")).strip()
    if not cmd:
        return fail("Empty command")
    params = b.get("params")
    if isinstance(params, str):
        params = json.loads(params) if params.strip() else None
    res = await robot.send(cmd, params)
    robot.add_event("info", f"Raw command: {cmd}")
    return ok(result=jsonable(res))


@routes.get("/api/status/raw")
async def status_raw(_):
    return ok(status=robot.status_raw, features=robot.slow.get("features"), supported=robot.supported)


@routes.post("/api/refresh")
async def refresh_all(_):
    robot.slow_at = robot.summary_at = 0
    robot._map_wanted.set()
    return ok()


async def on_startup(app):
    robot.load_auth()
    if robot.user_data:
        asyncio.create_task(robot.start())


async def on_cleanup(app):
    await robot.stop()


def main() -> None:
    logging.basicConfig(level=os.environ.get("ROBOVAC_LOG", "INFO"), format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("roborock").setLevel(logging.WARNING)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    app = web.Application(middlewares=[errors])
    app.add_routes(routes)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    web.run_app(app, port=PORT, access_log=None, print=lambda *_: log.info("Listening on :%s", PORT))


if __name__ == "__main__":
    main()
