import argparse
import json
import os
import requests
import sys
from time import sleep
from datetime import datetime, time

from selenium import webdriver
from selenium.common.exceptions import ElementClickInterceptedException
from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from amtrak_parse import parse_trains_from_html


def run_parse_file(path: str, expect_count: int | None) -> list:
    with open(path, encoding="utf-8") as f:
        html = f.read()
    rows = parse_trains_from_html(html)
    if not rows:
        print("parse_trains_from_html: no train cards found", file=sys.stderr)
        sys.exit(1)
    if expect_count is not None and len(rows) != expect_count:
        print(
            f"expected {expect_count} trains, got {len(rows)}",
            file=sys.stderr,
        )
        sys.exit(1)
    return rows


def run_selenium(
    source_station: str, destination_station: str, date: str, headless: bool = False
) -> list:
    options = Options()
    if headless:
        options.add_argument("--headless")
        # options.binary_location = "/snap/bin/geckodriver" # /snap/firefox/8247/usr/lib/firefox/geckodriver"
    service = Service(executable_path="/snap/firefox/8247/usr/lib/firefox/geckodriver")
    print("Initializing webdriver.Firefox...")
    driver = webdriver.Firefox(options=options, service=service)
    print("Initialized webdriver.Firefox...")
    try:
        driver.get("https://www.amtrak.com/home")

        print("Loaded the first page. Now waiting for reject button...")
        reject_button = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable(
                (By.XPATH, "//button[contains(text(), 'Reject All')]")
            )
        )
        print("About to click the reject button...")
        reject_button.click()

        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, ".station-input"))
        )

        driver.find_element(By.ID, "am-form-field-control-0").send_keys(source_station)
        driver.find_element(By.ID, "am-form-field-control-2").send_keys(
            destination_station
        )
        driver.find_element(By.ID, "am-form-field-control-4").send_keys(date)

        find_trains_button = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CLASS_NAME, "search-btn"))
        )
        sleep(1)
        find_trains_button.click()

        WebDriverWait(driver, 60).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "am-journey-card"))
        )

        rows = []
        while True:
            current_cards = driver.find_elements(By.CSS_SELECTOR, "am-journey-card")
            rows.extend(parse_trains_from_html(driver.page_source))

            next_buttons = driver.find_elements(
                By.CSS_SELECTOR,
                "li.pagination-next[aria-disabled='false'] a.page-link",
            )
            if not next_buttons:
                break

            next_button = next_buttons[0]
            # Keep paginator away from Amtrak's sticky bottom CTA bar.
            driver.execute_script(
                "arguments[0].scrollIntoView({block: 'center', inline: 'nearest'});",
                next_button,
            )
            try:
                next_button.click()
            except ElementClickInterceptedException:
                # Fallback when fixed overlays still intercept pointer events.
                driver.execute_script("arguments[0].click();", next_button)
            if current_cards:
                WebDriverWait(driver, 20).until(EC.staleness_of(current_cards[0]))
            WebDriverWait(driver, 20).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "am-journey-card"))
            )

        if not rows:
            print("parse_trains_from_html: no train cards found", file=sys.stderr)
            sys.exit(1)
        return rows
    finally:
        driver.quit()


def _parse_clock_time(raw: str) -> time | None:
    text = (raw or "").strip()
    if not text:
        return None
    for fmt in ("%H:%M", "%I:%M %p", "%I:%M%p"):
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            pass
    return None


def filter_trains(
    trains: list,
    earliest_arrival: str | None,
    latest_arrival: str | None,
    maximum_price: float | None,
) -> list:
    earliest_t = _parse_clock_time(earliest_arrival or "")
    latest_t = _parse_clock_time(latest_arrival or "")

    filtered_trains = []
    for train in trains:
        arrives_t = _parse_clock_time(train.get("arrives", ""))
        if earliest_t and arrives_t and arrives_t < earliest_t:
            continue
        if latest_t and arrives_t and arrives_t > latest_t:
            continue
        if (
            maximum_price is not None
            and train.get("lowest_price_usd") is not None
            and train["lowest_price_usd"] > maximum_price
        ):
            continue
        filtered_trains.append(train)
    return filtered_trains


def _format_message(trains: list, date: str) -> str:
    message = ""
    for train in trains:
        message += f"Train {train['train_number']} {train['train_name']} departing {train['departs']} and arriving {train['arrives']} on {date} is now available for ${train['lowest_price_usd']}. "
    return message


def send_alert(message: str, routing_key: str) -> None:
    url = "https://events.pagerduty.com/v2/enqueue"
    headers = {"Content-Type": "application/json"}

    payload = {
        "routing_key": routing_key,
        "event_action": "trigger",
        "payload": {
            "summary": message,
            "source": "Amtrak Fare Search",
            "severity": "critical",
        },
    }

    response = requests.post(url, headers=headers, data=json.dumps(payload))

    if response.status_code == 202:
        print("Notification successfully sent to PagerDuty.")
    else:
        print(f"Failed to send notification: {response.text}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Amtrak fare search (Selenium) or parse saved Select Train HTML.",
    )
    parser.add_argument(
        "--html-file",
        metavar="PATH",
        help="Parse a saved HTML file only (no browser).",
    )
    parser.add_argument(
        "--expect-count",
        type=int,
        default=None,
        help="If set, exit with error unless exactly this many trains are parsed.",
    )
    parser.add_argument(
        "--source-station",
        default=None,
        metavar="ORIGIN",
        help="Origin station code or search text (example: SYR).",
    )
    parser.add_argument(
        "--destination-station",
        default=None,
        metavar="DEST",
        help="Destination station code or search text (example: NYP).",
    )
    parser.add_argument(
        "--date",
        default=None,
        metavar="DATE",
        help="Travel date for the date field, e.g. MM/DD/YYYY (example: 04/16/2026).",
    )
    parser.add_argument(
        "--earliest-arrival",
        default=None,
        metavar="TIME",
        help="Earliest arrival time filter placeholder (example: 07:00).",
    )
    parser.add_argument(
        "--latest-arrival",
        default=None,
        metavar="TIME",
        help="Latest arrival time filter placeholder (example: 21:30).",
    )
    parser.add_argument(
        "--maximum-price",
        type=float,
        default=None,
        metavar="USD",
        help="Maximum price filter placeholder in USD (example: 120).",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        default=False,
        help="Run Firefox without a visible window.",
    )
    args = parser.parse_args()

    if args.html_file:
        rows = run_parse_file(args.html_file, args.expect_count)
    else:
        if args.expect_count is not None:
            print(
                "--expect-count applies only with --html-file; ignoring",
                file=sys.stderr,
            )
        missing = [
            name
            for name, val in (
                ("--source-station", args.source_station),
                ("--destination-station", args.destination_station),
                ("--date", args.date),
            )
            if not val
        ]
        if missing:
            parser.error(
                "the following arguments are required for a live search: "
                + ", ".join(missing)
            )
        rows = run_selenium(
            args.source_station,
            args.destination_station,
            args.date,
            headless=args.headless,
        )
    filtered_rows = filter_trains(
        rows, args.earliest_arrival, args.latest_arrival, args.maximum_price
    )
    message = _format_message(filtered_rows, args.date)
    if filtered_rows:
        print(message)
    else:
        print("No trains found within filters.")
    if filtered_rows and os.getenv("PAGERDUTY_ROUTING_KEY"):
        send_alert(message, os.getenv("PAGERDUTY_ROUTING_KEY"))


if __name__ == "__main__":
    main()
