"""Playlist queue items and persistence."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from velox_player.vpn.profiles import DEFAULT_CONFIG_DIR

DEFAULT_PLAYLIST_PATH = DEFAULT_CONFIG_DIR / "playlist.json"


@dataclass
class MediaItem:
    """A local media file or network stream in the player queue."""

    source: str
    title: str
    is_stream: bool = False
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    last_ping_ms: float | None = None

    @classmethod
    def from_source(cls, source: str, title: str | None = None) -> "MediaItem":
        cleaned = source.strip().strip('"')
        is_stream = "://" in cleaned
        if not title:
            if is_stream:
                title = cleaned.split("://", 1)[1].split("/", 1)[0] or cleaned
            else:
                title = Path(cleaned).name or cleaned
        return cls(source=cleaned, title=title, is_stream=is_stream)


class PlaylistStore:
    """Saves and loads playlist items."""

    def __init__(self, path: str | Path = DEFAULT_PLAYLIST_PATH) -> None:
        self.path = Path(path)

    def load(self) -> list[MediaItem]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return []
        items = raw.get("items", []) if isinstance(raw, dict) else raw
        result: list[MediaItem] = []
        for entry in items:
            try:
                result.append(MediaItem(**entry))
            except TypeError:
                continue
        return result

    def save(self, items: list[MediaItem]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "items": [asdict(item) for item in items]}
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
