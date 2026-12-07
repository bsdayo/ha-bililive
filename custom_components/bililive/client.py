"""Small Bilibili web danmaku client; protocol adapted from blivedm (MIT).

Copyright (c) 2018 xfgryujk; Copyright (c) 2026 bsdayo.
See LICENSE in this directory.
"""

import asyncio
from collections.abc import Callable
from http.cookies import SimpleCookie
import hashlib
import json
import logging
import struct
import time
from urllib.parse import urlencode
import zlib

import aiohttp
import brotli
from yarl import URL

_LOGGER = logging.getLogger(__name__)
_HEADER = struct.Struct(">IHHII")
_API = "https://api.live.bilibili.com"
_NAV = "https://api.bilibili.com/x/web-interface/nav"
_HOME = "https://www.bilibili.com/"
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
    ),
    "Referer": "https://live.bilibili.com/",
}
_WBI_INDEXES = (
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
    27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
)


class BiliLiveError(Exception):
    """Bilibili is temporarily unavailable or rejected a connection."""


class AuthenticationError(BiliLiveError):
    """The supplied SESSDATA is no longer logged in."""


class InvalidRoomError(BiliLiveError):
    """The requested room does not exist."""


def _packet(operation: int, body: dict) -> bytes:
    data = json.dumps(body).encode()
    return _HEADER.pack(16 + len(data), 16, 1, operation, 1) + data


def _unpack(data: bytes) -> list[tuple[int, dict | None]]:
    """Decode a binary frame, including compressed batches."""
    packets = []
    offset = 0
    while offset < len(data):
        size, header_size, version, operation, _ = _HEADER.unpack_from(data, offset)
        if not 16 <= header_size <= size <= len(data) - offset:
            raise ValueError("Invalid packet length")
        body = data[offset + header_size : offset + size]
        offset += size
        if operation == 3:
            packets.append((3, None))
            # Heartbeat replies can have uncounted echoed bytes at the end.
            break
        if operation not in (5, 8):
            continue
        if version in (2, 3):
            decode = zlib.decompress if version == 2 else brotli.decompress
            packets.extend(_unpack(decode(body)))
        elif body:
            packets.append((operation, json.loads(body)))
    return packets


def _danmaku(command: dict, room_id: int) -> dict | None:
    if command.get("cmd", "").split(":", 1)[0] != "DANMU_MSG":
        return None
    info = command["info"]
    event = {
        "room_id": room_id,
        "text": info[1],
        "uid": info[2][0],
        "username": info[2][1],
        "timestamp_ms": info[0][4] if len(info[0]) > 4 else None,
    }
    if len(info[2]) > 2:
        event["is_admin"] = bool(info[2][2])
    if len(info) > 7:
        event["guard_level"] = info[7]
    if len(info) > 3 and len(info[3]) >= 4:
        event["medal"] = {
            "level": info[3][0], "name": info[3][1], "room_id": info[3][3]
        }
    if len(info[0]) > 15 and isinstance(info[0][15], dict):
        base = (info[0][15].get("user") or {}).get("base") or {}
        if base.get("face"):
            event["avatar_url"] = base["face"]
    return event


class BiliLiveClient:
    """One room and one isolated, externally managed aiohttp session."""

    def __init__(
        self, session: aiohttp.ClientSession, room_id: int, sessdata: str = ""
    ) -> None:
        self._session = session
        self.room_id = room_id
        self._sessdata = sessdata
        self._uid = 0
        self._buvid = ""
        self._wbi_key = ""
        self._token = ""
        self._hosts: list[dict] = []
        self._connected_at = 0.0
        if sessdata:
            cookies = SimpleCookie()
            cookies["SESSDATA"] = sessdata
            cookies["SESSDATA"]["domain"] = ".bilibili.com"
            cookies["SESSDATA"]["path"] = "/"
            session.cookie_jar.update_cookies(cookies)

    async def _get(self, url: str, params: dict | None = None) -> dict:
        async with self._session.get(
            url, params=params, headers=_HEADERS,
            timeout=aiohttp.ClientTimeout(total=15),
        ) as response:
            response.raise_for_status()
            try:
                return await response.json()
            except ValueError as err:
                raise BiliLiveError("Invalid API response") from err

    async def _check_login(self) -> None:
        result = await self._get(_NAV)
        data = result.get("data") or {}
        if self._sessdata and (
            result["code"] == -101
            or (result["code"] == 0 and data.get("isLogin") is False)
        ):
            raise AuthenticationError("SESSDATA expired")
        if result["code"] not in (0, -101):
            raise BiliLiveError(f"Login API error {result['code']}")
        self._uid = data.get("mid", 0) if self._sessdata else 0
        images = data.get("wbi_img")
        if not images:
            raise BiliLiveError("WBI keys unavailable")
        key = "".join(
            images[name].rsplit("/", 1)[-1].split(".")[0]
            for name in ("img_url", "sub_url")
        )
        self._wbi_key = "".join(key[index] for index in _WBI_INDEXES)

    async def async_prepare(self) -> int:
        """Validate the room and credentials, and get a fresh WebSocket token."""
        result = await self._get(
            f"{_API}/room/v1/Room/get_info", {"room_id": self.room_id}
        )
        if result["code"] == 1:
            raise InvalidRoomError("Room not found")
        if result["code"] != 0:
            raise BiliLiveError(f"Room API error {result['code']}")
        self.room_id = result["data"]["room_id"]

        if not self._buvid:
            async with self._session.get(
                _HOME, headers=_HEADERS, timeout=aiohttp.ClientTimeout(total=15)
            ) as response:
                response.raise_for_status()
                await response.read()
            cookie = self._session.cookie_jar.filter_cookies(URL(_HOME)).get("buvid3")
            if not cookie:
                raise BiliLiveError("buvid3 unavailable")
            self._buvid = cookie.value

        await self._check_login()
        params = {"id": self.room_id, "type": 0, "wts": int(time.time())}
        query = urlencode(sorted(params.items()))
        params["w_rid"] = hashlib.md5((query + self._wbi_key).encode()).hexdigest()
        result = await self._get(
            f"{_API}/xlive/web-room/v1/index/getDanmuInfo", params
        )
        if result["code"] != 0:
            raise BiliLiveError(f"Danmaku API error {result['code']}")
        self._token = result["data"]["token"]
        self._hosts = result["data"]["host_list"]
        if not self._token or not self._hosts:
            raise BiliLiveError("Danmaku servers unavailable")
        return self.room_id

    async def async_run(self, on_message: Callable[[dict], None]) -> None:
        """Receive messages until cancelled or the account needs reauthentication."""
        delay = 5
        server = 0
        while True:
            self._connected_at = 0
            try:
                if not self._hosts:
                    await self.async_prepare()
                await self._listen(self._hosts[server % len(self._hosts)], on_message)
            except AuthenticationError:
                raise
            except (BiliLiveError, aiohttp.ClientError, TimeoutError, OSError) as err:
                if self._connected_at and time.monotonic() - self._connected_at >= 60:
                    delay = 5
                _LOGGER.warning("Room %s disconnected (%s); retry in %ss", self.room_id, err, delay)
            self._hosts = []
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)
            server += 1

    async def _listen(self, host: dict, on_message: Callable[[dict], None]) -> None:
        url = f"wss://{host['host']}:{host['wss_port']}/sub"
        async with self._session.ws_connect(
            url, headers=_HEADERS,
            timeout=aiohttp.ClientWSTimeout(ws_close=5),
        ) as websocket:
            await websocket.send_bytes(_packet(7, {
                "uid": self._uid, "roomid": self.room_id, "protover": 3,
                "platform": "web", "type": 2, "buvid": self._buvid, "key": self._token,
            }))
            authenticated = False
            auth_deadline = time.monotonic() + 10
            last_heartbeat = time.monotonic()
            next_heartbeat = last_heartbeat
            next_login = last_heartbeat + 600
            while True:
                now = time.monotonic()
                if not authenticated:
                    deadline = auth_deadline
                    if now >= deadline:
                        raise BiliLiveError("WebSocket authentication timed out")
                else:
                    if now - last_heartbeat >= 90:
                        raise BiliLiveError("Heartbeat timed out")
                    if now >= next_heartbeat:
                        await websocket.send_bytes(_packet(2, {}))
                        next_heartbeat = now + 30
                    if self._sessdata and now >= next_login:
                        await self._check_login()
                        next_login = time.monotonic() + 600
                    deadline = min(next_heartbeat, last_heartbeat + 90)
                    if self._sessdata:
                        deadline = min(deadline, next_login)
                try:
                    message = await asyncio.wait_for(
                        websocket.receive(), max(0.01, deadline - time.monotonic())
                    )
                except TimeoutError:
                    continue
                if message.type in (
                    aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED,
                    aiohttp.WSMsgType.CLOSING, aiohttp.WSMsgType.ERROR,
                ):
                    raise BiliLiveError("WebSocket closed")
                if message.type != aiohttp.WSMsgType.BINARY:
                    continue
                try:
                    packets = await asyncio.to_thread(_unpack, message.data)
                except (ValueError, struct.error, zlib.error, brotli.error):
                    _LOGGER.debug("Ignoring malformed frame in room %s", self.room_id)
                    continue
                for operation, body in packets:
                    if operation == 8:
                        if body.get("code") != 0:
                            raise BiliLiveError("WebSocket token rejected")
                        authenticated = True
                        self._connected_at = last_heartbeat = time.monotonic()
                        _LOGGER.debug("Connected to room %s", self.room_id)
                    elif operation == 3:
                        last_heartbeat = time.monotonic()
                    elif operation == 5 and authenticated:
                        try:
                            event = _danmaku(body, self.room_id)
                        except (KeyError, IndexError, TypeError, AttributeError):
                            _LOGGER.debug("Ignoring malformed message in room %s", self.room_id)
                            continue
                        if event is not None:
                            on_message(event)
