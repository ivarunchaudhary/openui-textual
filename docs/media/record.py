"""Record the README GIFs from the Textual replay app."""

import asyncio
import os
import sys
from io import BytesIO
from pathlib import Path

from cairosvg import svg2png
from PIL import Image
from textual.pilot import Pilot
from textual.widgets import Button, DataTable, Input, Select, TabbedContent, TabPane

from openui_textual.cli import ReplayApp
from openui_textual.demo import TicketDesk

MEDIA = Path(__file__).resolve().parent
EXAMPLES = MEDIA.parents[1] / "examples"
SIZE = (96, 30)
FONT = "Menlo" if sys.platform == "darwin" else "DejaVu Sans Mono"
Frame = tuple[str, int]


def save_gif(name: str, frames: list[Frame]) -> None:
    images = []
    for svg, _ in frames:
        svg = svg.replace("font-family: Fira Code, monospace;", f"font-family: {FONT};")
        png = svg2png(bytestring=svg.encode(), output_width=960)
        with Image.open(BytesIO(png)) as image:
            images.append(image.convert("P", palette=Image.Palette.ADAPTIVE))
    images[0].save(
        MEDIA / f"{name}.gif",
        save_all=True,
        append_images=images[1:],
        duration=[duration for _, duration in frames],
        loop=0,
        optimize=True,
    )


async def settle(pilot: Pilot[None]) -> None:
    await pilot.pause()
    while pilot.app.workers:
        await pilot.app.workers.wait_for_complete()
    await pilot.pause()


async def click_tab(pilot: Pilot[None], index: int) -> None:
    tabs = pilot.app.query_one(TabbedContent)
    pane = list(tabs.query(TabPane))[index]
    assert pane.id is not None
    await pilot.click(tabs.get_tab(pane.id))
    await pilot.pause()
    assert tabs.active == pane.id


async def record_dashboard() -> None:
    program = (EXAMPLES / "dashboard.oui").read_text(encoding="utf-8")
    app = ReplayApp(program, cps=240)
    frames: list[Frame] = []
    async with app.run_test(size=SIZE) as pilot:
        while app.workers:
            if app.query(".openui-cardheader"):
                frames.append((app.export_screenshot(title="OpenUI Textual · Dashboard"), 230))
            await pilot.pause(0.23)
        await pilot.pause()
        frames.append((app.export_screenshot(title="OpenUI Textual · Dashboard"), 2100))
        await click_tab(pilot, 1)
        frames.append((app.export_screenshot(title="OpenUI Textual · Dashboard"), 2300))
    save_gif("dashboard", frames)


async def record_tickets() -> None:
    program = (EXAMPLES / "tickets.oui").read_text(encoding="utf-8")
    desk = TicketDesk()
    app = ReplayApp(
        program,
        cps=12_000,
        tool_provider={"list_tickets": desk.list_tickets, "create_ticket": desk.create_ticket},
    )
    frames: list[Frame] = []

    def capture(duration: int) -> None:
        frames.append((app.export_screenshot(title="OpenUI Textual · Support desk"), duration))

    async with app.run_test(size=SIZE) as pilot:
        await settle(pilot)
        capture(1500)
        queue = app.query_one(Select)
        await pilot.click(queue)
        capture(700)
        await pilot.press("down", "enter")
        await settle(pilot)
        assert queue.value == "closed"
        capture(1500)
        await click_tab(pilot, 1)
        capture(1500)
        await click_tab(pilot, 0)
        await pilot.click(queue)
        await pilot.press("up", "enter")
        await settle(pilot)
        assert queue.value == "open"
        await pilot.click(app.query_one(Input))
        await pilot.press(*"Add export retry")
        capture(1400)
        await pilot.click(app.query_one(Button))
        await settle(pilot)
        assert app.query_one(DataTable).get_row_at(2)[1].plain == "Add export retry"
        capture(2400)
    save_gif("tickets", frames)


async def main() -> None:
    os.environ.pop("NO_COLOR", None)
    await record_dashboard()
    await record_tickets()


if __name__ == "__main__":
    asyncio.run(main())
