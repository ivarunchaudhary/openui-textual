"""Deterministic in-memory tools for the offline ticket demo."""

from __future__ import annotations

import asyncio

from .lang.operators import string
from .lang.values import Value


class TicketDesk:
    def __init__(self) -> None:
        self._tickets = [
            {"id": "T-101", "title": "Restore export access", "status": "open", "priority": "High"},
            {"id": "T-102", "title": "Update help text", "status": "open", "priority": "Low"},
            {
                "id": "T-103",
                "title": "Fix a billing typo",
                "status": "closed",
                "priority": "Normal",
            },
        ]

    async def list_tickets(self, args: dict[str, Value]) -> object:
        await asyncio.sleep(0.15)
        rows = [row.copy() for row in self._tickets if row["status"] == args.get("status")]
        return {
            "rows": rows,
            "priorities": [
                sum(row["priority"] == item for row in rows) for item in ("High", "Normal", "Low")
            ],
        }

    async def create_ticket(self, args: dict[str, Value]) -> object:
        title = string(args.get("title")).strip()
        if not title or len(title) > 80:
            raise ValueError("A ticket title of 1–80 characters is required")
        await asyncio.sleep(0.15)
        row = {
            "id": f"T-{101 + len(self._tickets)}",
            "title": title,
            "status": "open",
            "priority": "Normal",
        }
        self._tickets.append(row)
        return row.copy()
