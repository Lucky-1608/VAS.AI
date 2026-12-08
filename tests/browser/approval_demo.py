"""Run against a local VAS frontend, API and worker configured with the fake planner."""

from __future__ import annotations

import argparse
import re
from time import monotonic, sleep
from uuid import uuid4

from playwright.sync_api import Browser, expect, sync_playwright


def check_run(browser: Browser, base_url: str, decision: str, width: int) -> None:
    context = browser.new_context(viewport={"width": width, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        page.goto(f"{base_url}/login")
        page.get_by_role("button", name="Try Demo", exact=True).click()
        task_title = f"Inspect west culvert {uuid4().hex[:8]}"
        page.get_by_placeholder("Give VAS a goal, question or task").fill("Prepare a drainage inspection checklist.")
        with page.expect_response(lambda r: r.url.endswith("/api/v1/goals") and r.request.method == "POST") as planned:
            page.get_by_title("Generate editable DAG plan").click()
        assert planned.value.json()["plan"]["is_fixture"] is True, "This regression expects the offline planner."
        page.get_by_role("button", name="+ Approval step").click()
        page.get_by_label("Task to save after approval").fill(task_title)
        page.get_by_role("button", name="Save v2").click()
        with page.expect_response(lambda r: r.url.endswith("/start") and r.request.method == "POST") as started:
            page.get_by_role("button", name="Execute plan").click()
        run_id = started.value.json()["id"]

        def read(path: str):
            response = context.request.get(f"{base_url}/api/v1/{path}")
            assert response.ok, (path, response.status)
            return response.json()

        def saved_count() -> int:
            return sum(task["title"] == task_title for task in read("personal/tasks"))

        assert saved_count() == 0
        if decision == "stop":
            page.get_by_role("button", name="Stop", exact=True).click()
        else:
            page.get_by_role("link", name="Review the pending action in Trust & Approvals").click(timeout=65000)
            expect(page.get_by_text(re.compile(re.escape(task_title))).first).to_be_visible()
            assert saved_count() == 0
            button = "Approve & execute" if decision == "approve" else "Reject"
            page.get_by_role("button", name=button, exact=True).click()

        expected = {"approve": "done", "reject": "blocked", "stop": "canceled"}[decision]
        deadline = monotonic() + 45
        while monotonic() < deadline:
            status = read(f"runs/{run_id}")["status"]
            if status == expected:
                break
            sleep(0.3)
        else:
            raise AssertionError(f"Expected {expected}, observed {status}")
        assert saved_count() == int(decision == "approve")
        if decision != "stop":
            page.get_by_role("link", name="View saved tasks").click()
            expect(page.get_by_text(re.compile("Tasks & Reminders"))).to_be_visible()
            page.reload()
            expect(page.get_by_text(re.compile("Tasks & Reminders"))).to_be_visible()
            task = page.get_by_role("checkbox", name=task_title)
            if decision == "approve":
                expect(task).to_be_visible()
                task.click()
                expect(task).to_be_checked()
                task.click()
                expect(task).not_to_be_checked()
            else:
                expect(task).to_have_count(0)
        print(f"{width}px {decision}: {expected}, {saved_count()} matching tasks", flush=True)
    finally:
        context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:5173")
    parser.add_argument("--chromium", help="Use an installed Chromium executable")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        try:
            for choice, viewport_width in [("approve", 1440), ("reject", 390), ("stop", 1440)]:
                check_run(browser, args.base_url.rstrip("/"), choice, viewport_width)
        finally:
            browser.close()
