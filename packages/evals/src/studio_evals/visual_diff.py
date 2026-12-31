"""Playwright visual screenshot diff gate (D-4.6).

Captures a before and after screenshot of a frontend ticket with headless Chromium,
compares them pixel by pixel, stores all three PNGs in the content-addressed blob store
and records the pixel delta. The cockpit renders the pair as a before/after slider.
"""

from __future__ import annotations

import asyncio
import dataclasses
import io
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from PIL import Image, ImageChops
from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.errors import StudioError
from studio_db.blobstore import BlobStore
from studio_db.models import Ticket, VisualDiff

DEFAULT_VIEWPORT = (1280, 800)
#: A channel difference below this is compression noise, not a visible change.
PIXEL_THRESHOLD = 16


class VisualDiffError(StudioError):
    """The visual diff could not be captured or compared."""

    code = "studio.visual_diff"


@dataclass(frozen=True, slots=True)
class ImageDelta:
    pixel_delta_percent: float
    changed_pixels: int
    total_pixels: int
    width: int
    height: int
    diff_png: bytes


@dataclass(frozen=True, slots=True)
class VisualDiffResult:
    id: str
    ticket_id: str
    before_blob: str
    after_blob: str
    diff_blob: str
    pixel_delta_percent: float
    changed_pixels: int
    total_pixels: int
    width: int
    height: int

    def to_dict(self) -> dict[str, object]:
        return dataclasses.asdict(self)


class Screenshotter(Protocol):
    async def capture(self, url: str, output: Path, width: int, height: int) -> None: ...


class NodePlaywrightScreenshotter:
    """Drives the workspace's Playwright Chromium through a small Node helper."""

    def __init__(self, script: Path | None = None) -> None:
        self.script = script or self._default_script()

    @staticmethod
    def _default_script() -> Path:
        env = os.environ.get("STUDIO_SCREENSHOT_SCRIPT")
        if env:
            return Path(env)
        return (
            Path(__file__).resolve().parents[4]
            / "apps"
            / "web"
            / "scripts"
            / "capture-screenshot.mjs"
        )

    async def capture(self, url: str, output: Path, width: int, height: int) -> None:
        if not self.script.exists():
            raise VisualDiffError(f"screenshot script not found: {self.script}")
        proc = await asyncio.create_subprocess_exec(
            "node",
            str(self.script),
            url,
            str(output),
            str(width),
            str(height),
            cwd=str(self.script.parent.parent),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        stdout, _ = await proc.communicate()
        if proc.returncode != 0:
            tail = stdout.decode("utf-8", errors="replace")[-1000:]
            raise VisualDiffError(
                f"screenshot capture failed for {url} ({proc.returncode}): {tail}"
            )
        if not await asyncio.to_thread(output.exists):
            raise VisualDiffError(f"screenshot script produced no file for {url}")


def compare_pngs(before: bytes, after: bytes, *, threshold: int = PIXEL_THRESHOLD) -> ImageDelta:
    """Pixel-diff two PNGs, padding the smaller canvas so size changes count."""
    try:
        before_img = Image.open(io.BytesIO(before)).convert("RGB")
        after_img = Image.open(io.BytesIO(after)).convert("RGB")
    except OSError as exc:
        raise VisualDiffError(f"could not decode screenshot PNG: {exc}") from exc

    width = max(before_img.width, after_img.width)
    height = max(before_img.height, after_img.height)
    if before_img.size != (width, height):
        padded = Image.new("RGB", (width, height), (0, 0, 0))
        padded.paste(before_img, (0, 0))
        before_img = padded
    if after_img.size != (width, height):
        padded = Image.new("RGB", (width, height), (0, 0, 0))
        padded.paste(after_img, (0, 0))
        after_img = padded

    diff = ImageChops.difference(before_img, after_img)
    mask = diff.convert("L").point(lambda value: 255 if value > threshold else 0)
    changed = int(mask.histogram()[255])
    total = width * height
    percent = round((changed / total) * 100, 4) if total else 0.0
    buffer = io.BytesIO()
    diff.save(buffer, format="PNG")
    return ImageDelta(
        pixel_delta_percent=percent,
        changed_pixels=changed,
        total_pixels=total,
        width=width,
        height=height,
        diff_png=buffer.getvalue(),
    )


class VisualDiffGate:
    """Captures before/after screenshots and persists their pixel diff."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        blobs: BlobStore,
        screenshotter: Screenshotter | None = None,
        viewport: tuple[int, int] = DEFAULT_VIEWPORT,
    ) -> None:
        self.session = session
        self.blobs = blobs
        self.screenshotter = screenshotter or NodePlaywrightScreenshotter()
        self.viewport = viewport

    async def capture(
        self,
        ticket: Ticket,
        *,
        before_url: str,
        after_url: str,
    ) -> VisualDiffResult:
        width, height = self.viewport
        with tempfile.TemporaryDirectory(prefix="studio-visual-") as tmp:
            before_path = Path(tmp) / "before.png"
            after_path = Path(tmp) / "after.png"
            await self.screenshotter.capture(before_url, before_path, width, height)
            await self.screenshotter.capture(after_url, after_path, width, height)
            before_bytes = before_path.read_bytes()
            after_bytes = after_path.read_bytes()

        delta = compare_pngs(before_bytes, after_bytes)
        before_sha = await self.blobs.put_binary(self.session, before_bytes, media_type="image/png")
        after_sha = await self.blobs.put_binary(self.session, after_bytes, media_type="image/png")
        diff_sha = await self.blobs.put_binary(self.session, delta.diff_png, media_type="image/png")
        row = VisualDiff(
            ticket_id=ticket.id,
            before_blob=before_sha,
            after_blob=after_sha,
            diff_blob=diff_sha,
            pixel_delta_percent=delta.pixel_delta_percent,
            changed_pixels=delta.changed_pixels,
            total_pixels=delta.total_pixels,
            width=delta.width,
            height=delta.height,
        )
        self.session.add(row)
        await self.session.flush()
        return VisualDiffResult(
            id=row.id,
            ticket_id=ticket.id,
            before_blob=before_sha,
            after_blob=after_sha,
            diff_blob=diff_sha,
            pixel_delta_percent=delta.pixel_delta_percent,
            changed_pixels=delta.changed_pixels,
            total_pixels=delta.total_pixels,
            width=delta.width,
            height=delta.height,
        )


__all__ = [
    "DEFAULT_VIEWPORT",
    "ImageDelta",
    "NodePlaywrightScreenshotter",
    "PIXEL_THRESHOLD",
    "Screenshotter",
    "VisualDiffError",
    "VisualDiffGate",
    "VisualDiffResult",
    "compare_pngs",
]
