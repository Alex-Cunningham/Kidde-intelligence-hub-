from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


DEFAULT_SOURCE_PROFILES = Path(__file__).resolve().parents[2] / "config/source_profiles.json"
_SPACE = re.compile(r"\s+")


@dataclass(frozen=True)
class SourceProfile:
    source_name: str
    aliases: tuple[str, ...]
    source_type: str
    canonical_host: str | None
    governed_brand_name: str | None
    market_code: str
    entity_namespace: str = "source_product"

    def canonicalize_url(self, value: str) -> str:
        parts = urlsplit(value)
        host = self.canonical_host or parts.hostname
        if not host:
            return value
        path = re.sub(r"/+", "/", parts.path).rstrip("/") or "/"
        return urlunsplit(("https", host, path, "", ""))


class SourceRegistry:
    def __init__(self, profiles: tuple[SourceProfile, ...]) -> None:
        self.profiles = profiles
        aliases: dict[str, SourceProfile] = {}
        for profile in profiles:
            for value in (profile.source_name, *profile.aliases):
                key = _key(value)
                previous = aliases.get(key)
                if previous is not None and previous != profile:
                    raise ValueError(f"source alias {value!r} is assigned to multiple profiles")
                aliases[key] = profile
        self._aliases = aliases

    @classmethod
    def from_file(cls, path: Path = DEFAULT_SOURCE_PROFILES) -> "SourceRegistry":
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("schema_version") != "1.0.0":
            raise ValueError("unsupported source profile schema version")
        rows = payload.get("sources")
        if not isinstance(rows, list) or not rows:
            raise ValueError("source profile registry requires a non-empty sources array")
        return cls(
            tuple(
                SourceProfile(
                    source_name=str(row["source_name"]).strip(),
                    aliases=tuple(str(value).strip() for value in row.get("aliases", [])),
                    source_type=str(row["source_type"]).strip(),
                    canonical_host=(str(row["canonical_host"]).strip() if row.get("canonical_host") else None),
                    governed_brand_name=(str(row["governed_brand_name"]).strip() if row.get("governed_brand_name") else None),
                    market_code=str(row.get("market_code") or "GLOBAL").strip().upper(),
                    entity_namespace=str(row.get("entity_namespace") or "source_product").strip(),
                )
                for row in rows
            )
        )

    def resolve(self, value: str) -> SourceProfile | None:
        return self._aliases.get(_key(value))

    def canonical_name(self, value: str) -> str:
        profile = self.resolve(value)
        return profile.source_name if profile else _SPACE.sub(" ", value).strip()


def _key(value: str) -> str:
    return _SPACE.sub(" ", value).strip().casefold()


_DEFAULT_REGISTRY: SourceRegistry | None = None


def default_source_registry() -> SourceRegistry:
    global _DEFAULT_REGISTRY
    if _DEFAULT_REGISTRY is None:
        _DEFAULT_REGISTRY = SourceRegistry.from_file()
    return _DEFAULT_REGISTRY
