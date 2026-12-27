"""Render a silent walkthrough from isolated Chrome captures and test observations."""

import base64
import json
import os
import subprocess
from html import escape
from pathlib import Path

import imageio_ffmpeg
from playwright.sync_api import sync_playwright

frames = Path(os.environ["DEMO_FRAMES"])
scenes = [
    (
        6,
        "Before registration",
        "A citizen describes a service problem. The official catalog prompts for the missing service and taluka. This is still a private draft.",
    ),
    (
        7,
        "Review the draft",
        "The citizen chooses irregular water supply in Nanded. Editing creates a new version. Only confirmation registers the report.",
    ),
    (
        "route",
        "Routine assignment",
        "A separate C004 fixture includes a confirmed pin, matching history and an eligible officer. Policy permits assignment. The vector is a test double.",
    ),
    (
        "warning",
        "Act before the deadline",
        "The test moves the deadline two hours away and scans twice. One warning and one work order reach the local HTTP receiver. A second report needs duplicate review.",
    ),
    (
        "linked",
        "Two citizens, one incident",
        "In a separate opt-in test both pins and valve IDs match. The transaction checks the active incident again. Each citizen keeps their own tracking number.",
    ),
    (
        "privacy",
        "Protected intake",
        "A general reviewer cannot open this C030 case. A cleared reviewer sees no name or location and requests clarification. The graph resumes without calling the embedding service.",
    ),
    (
        5,
        "Human oversight",
        "This review screen uses the legacy road fixture. The reviewer inspects a proposed route and records a reason before the worker resumes.",
    ),
    (
        3,
        "Document the repair",
        "In the manual road scenario, the assigned officer records work completed. Physical repairs require human evidence.",
    ),
    (
        4,
        "Citizen follow-up",
        "The citizen sees the resolution and can confirm it or dispute it. All examples use synthetic data and local authentication fixtures.",
    ),
]
with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": 1600, "height": 900})
    with subprocess.Popen(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-loglevel",
            "error",
            "-f",
            "image2pipe",
            "-framerate",
            "1",
            "-i",
            "pipe:0",
            "-c:v",
            "libx264",
            "-threads",
            "3",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-y",
            os.getenv("DEMO_OUTPUT", "../../CivicAI-demo.mp4"),
        ],
        stdin=subprocess.PIPE,
    ) as encoder:
        for n, (key, title, description) in enumerate(scenes, 1):
            if isinstance(key, int):
                panel = (
                    '<img width="1080" src="data:image/png;base64,'
                    + base64.b64encode((frames / f"{key}.png").read_bytes()).decode()
                    + '">'
                )
            else:
                data = json.loads((frames / f"{key}.json").read_text())
                panel = (
                    "<article><b>INTEGRATION TEST  /  OBSERVED RESULTS</b>"
                    + "".join(
                        f"<section>{k.replace('_', ' ').upper()}<div>{escape(str(value))}</div></section>"
                        for k, value in data.items()
                    )
                    + "</article>"
                )
            page.set_content(
                f"""<style>body{{background:#082a31;color:white;font:26px/1.45 Arial;padding:48px;margin:0}}header,b{{color:#68e9c3;letter-spacing:3px;font:bold 20px Arial}}main{{display:flex;gap:42px;align-items:center;height:780px}}aside{{width:380px}}h1{{font-size:51px;line-height:1.05}}p{{color:#c2dce1}}img,article{{border-radius:20px}}article{{background:#103e47;width:950px;padding:50px}}section{{font-size:17px;color:#8cc4c3;border-top:1px solid #467175;padding-top:17px;margin-top:24px}}div{{font:30px monospace;color:white}}</style><header>CIVIC AI　 /　 LOCAL DEMONSTRATION　　　 0{n}　 /　09</header><main><aside><h1>{title}</h1><p>{description}</p></aside>{panel}</main>"""
            )
            encoder.stdin.write(page.screenshot() * 14)
        encoder.stdin.close()
        assert encoder.wait() == 0
    browser.close()
