"""
Контракт данных:
- типы, обязательность, диапазоны
- field_validator
- model_validator (согласованность полей)
- демонстрация на битых записях
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Optional

from pydantic import (
    BaseModel,
    Field,
    field_validator,
    model_validator,
    ValidationError,
)


class QuoteContract(BaseModel):
    business_key: str = Field(..., min_length=10, max_length=80)
    quote: str = Field(..., min_length=10, max_length=2000)
    author: str = Field(..., min_length=2, max_length=200)
    tags: list[str] = Field(default_factory=list)
    author_birth_date: Optional[str] = None
    author_birth_location: Optional[str] = None
    author_bio: Optional[str] = None
    author_url: Optional[str] = None
    source: str = Field(..., alias="_source")
    source_url: Optional[str] = Field(None, alias="_source_url")
    collected_at: str = Field(..., alias="_collected_at")
    parser_version: str = Field(..., alias="_parser_version")
    status: int = Field(..., alias="_status")
    source_page_url: Optional[str] = None
    api_id: Optional[int] = None

    model_config = {"populate_by_name": True, "extra": "ignore"}

    @field_validator("quote")
    @classmethod
    def quote_must_have_letters(cls, v: str) -> str:
        if not re.search(r"[A-Za-zА-Яа-я]", v):
            raise ValueError("quote must contain at least one letter")
        return v

    @field_validator("author")
    @classmethod
    def author_no_digits_only(cls, v: str) -> str:
        if re.fullmatch(r"[\d\s]+", v):
            raise ValueError("author cannot be digits-only")
        return v

    @field_validator("tags")
    @classmethod
    def tags_normalized(cls, v: list) -> list[str]:
        out = []
        for t in v:
            if not isinstance(t, str):
                raise ValueError("each tag must be str")
            t2 = t.strip().lower()
            if t2:
                out.append(t2)
        return sorted(set(out))

    @field_validator("business_key")
    @classmethod
    def key_format(cls, v: str) -> str:
        if not re.match(r"^[a-z0-9-]+_[0-9a-f]{16}$", v):
            raise ValueError("business_key must be slug_hex16")
        return v

    @field_validator("collected_at")
    @classmethod
    def iso_utc(cls, v: str) -> str:
        # accept ISO 8601
        try:
            datetime.fromisoformat(v.replace("Z", "+00:00"))
        except Exception as e:
            raise ValueError(f"collected_at must be ISO 8601 UTC: {e}")
        return v

    @model_validator(mode="after")
    def consistency(self) -> "QuoteContract":
        if self.api_id is not None and "dummyjson" not in (self.source or ""):
            raise ValueError("api_id present but source is not dummyjson")
        if self.quote.strip().casefold() == self.author.strip().casefold():
            raise ValueError("quote text must differ from author name")
        if not (200 <= self.status < 300):
            raise ValueError("status must be 2xx")
        return self


def validate_records(records: list[dict]) -> tuple[list[dict], list[dict]]:
    """Returns (valid, rejects_with_reason)"""
    valid = []
    rejects = []
    for rec in records:
        try:
            obj = QuoteContract.model_validate(rec)
            valid.append(obj.model_dump(by_alias=True))
        except ValidationError as e:
            errs = []
            for err in e.errors():
                loc = ".".join(str(x) for x in err.get("loc", []))
                errs.append(f"{loc}: {err.get('msg')}")
            rejects.append({
                "payload": rec,
                "reason": "; ".join(errs),
                "step": "contract",
            })
    return valid, rejects


# Demo испорченные данные

BROKEN_EXAMPLES = [
    {
        "name": "missing quote",
        "data": {
            "business_key": "test_abcdef0123456789",
            "quote": "",
            "author": "Someone",
            "_source": "quotes.toscrape.com",
            "_collected_at": "2026-01-01T00:00:00Z",
            "_parser_version": "v1",
            "_status": 200,
            "tags": [],
        },
    },
    {
        "name": "quote no letters",
        "data": {
            "business_key": "test_abcdef0123456789",
            "quote": "12345 !@#$",
            "author": "Someone",
            "_source": "quotes.toscrape.com",
            "_collected_at": "2026-01-01T00:00:00Z",
            "_parser_version": "v1",
            "_status": 200,
            "tags": [],
        },
    },
    {
        "name": "bad business_key format",
        "data": {
            "business_key": "NOT_A_VALID_KEY",
            "quote": "A valid looking quote text here.",
            "author": "Someone",
            "_source": "quotes.toscrape.com",
            "_collected_at": "2026-01-01T00:00:00Z",
            "_parser_version": "v1",
            "_status": 200,
            "tags": [],
        },
    },
    {
        "name": "api_id with wrong source",
        "data": {
            "business_key": "test_abcdef0123456789",
            "quote": "A valid looking quote text here.",
            "author": "Someone",
            "_source": "quotes.toscrape.com",
            "_collected_at": "2026-01-01T00:00:00Z",
            "_parser_version": "v1",
            "_status": 200,
            "tags": [],
            "api_id": 42,
        },
    },
    {
        "name": "quote == author",
        "data": {
            "business_key": "test_abcdef0123456789",
            "quote": "Albert Einstein",
            "author": "Albert Einstein",
            "_source": "dummyjson.com/quotes",
            "_collected_at": "2026-01-01T00:00:00Z",
            "_parser_version": "v1",
            "_status": 200,
            "tags": [],
        },
    },
    {
        "name": "status not 2xx",
        "data": {
            "business_key": "test_abcdef0123456789",
            "quote": "A valid looking quote text here.",
            "author": "Someone",
            "_source": "dummyjson.com/quotes",
            "_collected_at": "2026-01-01T00:00:00Z",
            "_parser_version": "v1",
            "_status": 404,
            "tags": [],
        },
    },
]


def demo_broken() -> list[dict]:
    results = []
    for ex in BROKEN_EXAMPLES:
        try:
            QuoteContract.model_validate(ex["data"])
            results.append({"check": ex["name"], "result": "PASSED (unexpected)", "error": ""})
        except ValidationError as e:
            msg = "; ".join(
                f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()
            )
            results.append({"check": ex["name"], "result": "REJECTED", "error": msg})
    return results


if __name__ == "__main__":
    print("=== Contract demo on broken records ===")
    for r in demo_broken():
        print(f"{r['check']}: {r['result']}")
        if r["error"]:
            print(f"  → {r['error'][:120]}")
