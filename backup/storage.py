import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def guild_dir(guild_id: int) -> Path:
    path = DATA_DIR / str(guild_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_snapshot(guild_id: int, snapshot_id: str, data: dict) -> Path:
    path = guild_dir(guild_id) / f"{snapshot_id}.json"
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def load_snapshot(guild_id: int, snapshot_id: str) -> dict | None:
    path = guild_dir(guild_id) / f"{snapshot_id}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def list_snapshots(guild_id: int) -> list[dict]:
    entries = []
    for path in sorted(guild_dir(guild_id).glob("*.json"), reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        entries.append(
            {
                "id": path.stem,
                "name": data.get("name") or path.stem,
                "captured_at": data.get("captured_at"),
                "roles": len(data.get("roles", [])),
                "categories": len(data.get("categories", [])),
                "channels": len(data.get("channels", [])),
                "emojis": len(data.get("emojis", [])),
            }
        )
    return entries


def delete_snapshot(guild_id: int, snapshot_id: str) -> bool:
    path = guild_dir(guild_id) / f"{snapshot_id}.json"
    if not path.exists():
        return False
    path.unlink()
    return True
