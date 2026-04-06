"""Parse Amtrak 'Select Train' search results from saved or live HTML."""

from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup, Tag

_PERIOD_TO_SUFFIX = {"a": "AM", "p": "PM"}


def _format_am_time(time_block: Tag | None) -> str:
    if not time_block:
        return ""
    t_el = time_block.select_one(".am-time__time")
    if not t_el:
        return ""
    time_part = t_el.get_text(strip=True)
    p_el = time_block.select_one(".am-time__time-period")
    if not p_el:
        return time_part
    period = p_el.get_text(strip=True).lower()
    suffix = _PERIOD_TO_SUFFIX.get(period, period.upper() if period else "")
    return f"{time_part} {suffix}".strip() if suffix else time_part


def _first_attr_prefix(tag: Tag | None, attr: str, prefix: str) -> Tag | None:
    if not tag:
        return None
    for el in tag.find_all(attrs={attr: re.compile(rf"^{re.escape(prefix)}")}):
        if isinstance(el, Tag):
            return el
    return None


def _train_number_and_name(card: Tag) -> tuple[str, str]:
    name_host = card.select_one('[amt-auto-test-id="search-result-train-name"]')
    number = ""
    name = ""
    if name_host:
        for sp in name_host.find_all("span", id=True):
            tid = sp.get("id", "")
            if tid.startswith("search-result-train-name_"):
                number = sp.get_text(strip=True)
                break
        if not number:
            spans = name_host.find_all("span", recursive=True)
            for sp in spans:
                txt = sp.get_text(strip=True)
                if txt.isdigit():
                    number = txt
                    break
        btn = name_host.find("button")
        if btn:
            name = btn.get_text(strip=True)
        elif not name:
            label = name_host.get_text(strip=True)
            if label:
                name = label
    return number, name


def _fares_labeled(card: Tag) -> list[dict[str, Any]]:
    """Pair class-of-service labels with price tags inside fare buttons."""
    fare_root = card.select_one("journey-card-fare-display")
    if not fare_root:
        return []
    out: list[dict[str, Any]] = []
    for btn in fare_root.select("button.class-fare, button[class*='class-fare']"):
        if not isinstance(btn, Tag):
            continue
        label_el = btn.select_one('[amt-auto-test-id^="auto-id-class-title"]')
        price_el = btn.select_one(".price-tag")
        if not price_el:
            continue
        raw = price_el.get_text(strip=True)
        try:
            amount = int(raw)
        except ValueError:
            amount = raw
        label = label_el.get_text(strip=True) if label_el else ""
        if label or amount is not None:
            out.append({"class_of_service": label, "price_usd": amount})
    return out


def parse_trains_from_html(html: str) -> list[dict[str, Any]]:
    """
    Extract train rows from Amtrak select-train HTML.

    Expects Angular-rendered ``am-journey-card`` elements. Returns a list of
    dicts with train_number, train_name, departs, arrives, duration, prices,
    lowest_price_usd, and fares (labeled when structure allows).
    """
    soup = BeautifulSoup(html, "html.parser")
    cards = soup.find_all("am-journey-card")
    if not cards:
        cards = soup.find_all("search-results-leg")

    rows: list[dict[str, Any]] = []
    for card in cards:
        if not isinstance(card, Tag):
            continue

        dep_el = _first_attr_prefix(card, "amt-auto-test-id", "journey-card-DEPARTS")
        arr_el = _first_attr_prefix(card, "amt-auto-test-id", "journey-card-ARRIVES")
        dur_el = _first_attr_prefix(card, "amt-auto-test-id", "journey-card-duration")

        number, name = _train_number_and_name(card)

        fares = _fares_labeled(card)
        price_ints: list[int] = []
        for f in fares:
            p = f.get("price_usd")
            if isinstance(p, int):
                price_ints.append(p)
        if not price_ints:
            for pt in card.select(".price-tag"):
                txt = pt.get_text(strip=True)
                if txt.isdigit():
                    price_ints.append(int(txt))

        row: dict[str, Any] = {
            "train_number": number,
            "train_name": name,
            "departs": _format_am_time(dep_el),
            "arrives": _format_am_time(arr_el),
            "duration": dur_el.get_text(strip=True) if dur_el else "",
            "prices_usd": price_ints,
            "lowest_price_usd": min(price_ints) if price_ints else None,
            "fares": fares,
        }
        rows.append(row)

    return rows
