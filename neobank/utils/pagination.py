"""Shared pagination helper used by every list endpoint.

`page` is always 0-indexed across this codebase: page 0 is the first page.
Every route handler that accepts a `page` query parameter passes it straight
through to this function without adjusting it, so changing that convention
here requires updating every caller in the same change.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Page:
    items: list
    page: int
    page_size: int
    total_items: int

    def total_pages(self) -> int:
        if self.page_size <= 0:
            return 0
        return (self.total_items + self.page_size - 1) // self.page_size

    def has_next(self) -> bool:
        return (self.page + 1) * self.page_size < self.total_items


def paginate(items: list, page: int, page_size: int, total_items: int) -> Page:
    return Page(items=items, page=page, page_size=page_size, total_items=total_items)


def offset_for_page(page: int, page_size: int) -> int:
    """The SQL OFFSET for 0-indexed `page`: page 0 -> offset 0, page 1 ->
    offset `page_size`, and so on."""
    return page * page_size
