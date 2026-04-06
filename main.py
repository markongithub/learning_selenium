import argparse
import json
import sys

from selenium import webdriver
from selenium.webdriver.common.by import By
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
    print(json.dumps(rows, indent=2))
    if expect_count is not None and len(rows) != expect_count:
        print(
            f"expected {expect_count} trains, got {len(rows)}",
            file=sys.stderr,
        )
        sys.exit(1)
    return rows


def run_selenium() -> None:
    driver = webdriver.Firefox()
    try:
        driver.get("https://www.amtrak.com/home")

        reject_button = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable(
                (By.XPATH, "//button[contains(text(), 'Reject All')]")
            )
        )
        reject_button.click()

        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, ".station-input"))
        )

        driver.find_element(By.ID, "am-form-field-control-0").send_keys("SYR")
        driver.find_element(By.ID, "am-form-field-control-2").send_keys("NYP")
        driver.find_element(By.ID, "am-form-field-control-4").send_keys("04/16/2026")

        find_trains_button = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CLASS_NAME, "search-btn"))
        )
        find_trains_button.click()

        WebDriverWait(driver, 60).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "am-journey-card"))
        )

        rows = parse_trains_from_html(driver.page_source)
        if not rows:
            print("parse_trains_from_html: no train cards found", file=sys.stderr)
            sys.exit(1)
        print(json.dumps(rows, indent=2))
    finally:
        driver.quit()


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
    args = parser.parse_args()

    if args.html_file:
        run_parse_file(args.html_file, args.expect_count)
    else:
        if args.expect_count is not None:
            print(
                "--expect-count applies only with --html-file; ignoring",
                file=sys.stderr,
            )
        run_selenium()


if __name__ == "__main__":
    main()
