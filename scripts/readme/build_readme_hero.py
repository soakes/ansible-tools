#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = ["fonttools==4.67.0", "brotli==1.2.0"]
# ///
"""Build the animated README banner and the GitHub social card.

The banner, assets/ansible-tools-readme-hero.svg, follows the soakes/cv README hero: the mark,
a two-line headline, a short body and a meta row on the left, and a generated scene on the
right. The scene is a bank-vault door. avv turns its wheel, the door swings open on its hinge
and the light from inside carries the value out to a chip; avs pours a new value in, the door
swings shut and the sealed !vault header lights. With reduced motion the door stands open.

The social card, assets/ansible-tools-social-card.png, is the same copy and scene recomposed
at 1280x640 and frozen open, rendered with headless Chrome or Chromium (set CHROME if neither
is found).

Edit the copy, layout or timing here and run `make readme-hero` rather than editing the
generated files. The headline is positioned from measured advances (see ADVANCE); if you
change its words, measure them again with measure_headline.py. Inter and JetBrains Mono (SIL
Open Font License 1.1) are the Google Fonts builds, kept on assets.netspeedy.io and pinned by
checksum in FAMILIES. They're subset to the characters the banner uses and embedded, and with
fontTools pinned as well, a rebuild gives the same bytes. The first run downloads the fonts.
"""

# A PEP 723 script is one file, so the fonts, the copy column, the scene and the social card
# all live here, past pylint's 1000 lines.
# pylint: disable=too-many-lines

from __future__ import annotations

import base64
import hashlib
import io
import itertools
import math
import os
import random
import shutil
import subprocess
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from fontTools import subset  # pylint: disable=import-error  # installed by uv run
from fontTools.ttLib import TTFont  # pylint: disable=import-error

ROOT = Path(__file__).resolve().parents[2]
REPO = "ansible-tools"
HERO = ROOT / "assets" / f"{REPO}-readme-hero.svg"
SOCIAL_CARD = ROOT / "assets" / f"{REPO}-social-card.png"
# assets.netspeedy.io's Cloudflare zone turns away urllib's default user agent.
USER_AGENT = "soakes-readme-hero"

# Violet for what's sealed, mint for what's read out of it, amber for a new value, on the
# navy and inks the other banners use.
BG = "#060B13"
TILE = "#101820"
INK = "#F1F5FA"
INK_2 = "#B5C0CD"
INK_3 = "#808D9E"
VIOLET = "#9B8CFF"
VIOLET_2 = "#D6CFFF"
VIOLET_3 = "#5A48D8"
MINT = "#3FE0A6"
MINT_2 = "#B6F6DC"
MINT_3 = "#13B07E"
AMBER = "#FFB300"

# Fonts: css class -> (source font, its sha256, weight range, embedded family name). A new
# version goes up on assets.netspeedy.io under a new filename, so these files never change.
FONT_HOST = "https://assets.netspeedy.io/versioned/fonts"
FONT_CACHE = Path.home() / ".cache" / "netspeedy-fonts"
FAMILIES = {
    "sans": (
        "inter-opsz-wght.4.001.ttf",
        "29160a80ff49ddcab2c97711247e08b1fab27a484a329ce8b813d820dc559031",
        "400 800",
        "Hero Sans",
    ),
    "mono": (
        "jetbrains-mono-wght.2.211.ttf",
        "48715a42ec242c21e9f02692891e147d022299a52e48d5e413e1a942193ffeda",
        "400 700",
        "Hero Mono",
    ),
}
FONT_CSS = (
    ".sans{font-family:'Hero Sans',-apple-system,'Segoe UI','Helvetica Neue',Arial,sans-serif;"
    "font-optical-sizing:auto;}"
    ".mono{font-family:'Hero Mono','SF Mono',Menlo,Consolas,monospace;}"
)
TWINKLE_CSS = (
    ".tw{animation:tw 5.2s ease-in-out infinite;transform-box:fill-box;transform-origin:center}"
    ".tw1{animation-duration:6.4s}.tw2{animation-duration:4.6s}.tw3{animation-duration:7.3s}"
    "@keyframes tw{0%,100%{opacity:.85}50%{opacity:.15}}"
)

# Starfield: seeded, so rebuilding gives the same sky. No star sits behind the copy.
STAR_SEED = 11
STARS = 110
TWINKLING = 16
COPY_BOX = (36, 30, 520, 340)

TITLE = "ansible-tools - read every secret, change one in place"
DESC = (
    "A bank-vault door on its hinge, with a spoked wheel on its face and bolt heads round its "
    "edge. avv turns the wheel and the door swings open, and light pours out and carries the "
    "value to a chip; avs pours a new value in, the door swings shut and the sealed !vault "
    "header lights."
)
HEADLINE = ("Read every ", "secret", ".", "Change one in place.")
# Headline advances in px, measured by measure_headline.py on Inter 800 at 44px (opsz 32,
# letter-spacing -1.3). The swash and the gradients are placed from these.
ADVANCE = {
    "Read every ": 225.55,
    "secret": 125.68,
    "Read every secret.": 361.13,
    "Change one in place.": 402.66,
}
BODY = [
    [("avv", True), (" prints a vars file with each ", False), ("!vault", True)],
    [("value decrypted, and ", False), ("avs", True), (" sets one without an editor.", False)],
]
META = ["DECRYPT", "ENCRYPT", "VERIFY", "IN PLACE"]

Point = tuple[float, float]


# Fonts


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def font_source(name: str, sha256: str) -> bytes:
    """A pinned source font from FONT_HOST, checked against its sha256 and cached."""
    cached = FONT_CACHE / name
    if cached.exists():
        data = cached.read_bytes()
        if hashlib.sha256(data).hexdigest() == sha256:
            return data
    data = fetch(f"{FONT_HOST}/{name}")
    if hashlib.sha256(data).hexdigest() != sha256:
        raise SystemExit(f"{FONT_HOST}/{name} doesn't match its pinned sha256")
    FONT_CACHE.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(data)
    return data


def subset_font(source: bytes, text: str) -> bytes:
    """The variable font cut down to the given characters, as woff2.

    Every axis is kept: trimming them with fontTools' instancer moved the headline's pixels.
    The source's head timestamp is kept too, so the same text always gives the same bytes.
    """
    font = TTFont(io.BytesIO(source), recalcTimestamp=False)
    options = subset.Options()
    options.hinting = False
    subsetter = subset.Subsetter(options)
    subsetter.populate(text=text)
    subsetter.subset(font)
    font.flavor = "woff2"
    out = io.BytesIO()
    font.save(out)
    return out.getvalue()


def collect_chars(svg: str) -> dict[str, set[str]]:
    """Characters rendered by each font class, inherited through groups."""
    chars: dict[str, set[str]] = {name: set() for name in FAMILIES}

    def family_of(element: ET.Element, inherited: str | None) -> str | None:
        for cls in (element.get("class") or "").split():
            if cls in FAMILIES:
                return cls
        return inherited

    def walk(element: ET.Element, inherited: str | None, in_text: bool) -> None:
        tag = element.tag.split("}")[-1]
        family = family_of(element, inherited)
        if tag in ("style", "title", "desc", "script"):
            return
        is_text = in_text or tag in ("text", "tspan", "textPath")
        if is_text and tag in ("text", "tspan", "textPath") and element.text:
            if family is None:
                raise SystemExit(f"text without a font class: {element.text!r}")
            chars[family].update(element.text)
        for child in element:
            walk(child, family, is_text)
            if is_text and child.tail and child.tail.strip():
                chars[family or "sans"].update(child.tail)

    walk(ET.fromstring(svg), None, False)
    return chars


def with_fonts(svg: str) -> str:
    """The SVG with one @font-face per family, subset to exactly the characters it renders."""
    faces = []
    for cls, used in collect_chars(svg).items():
        if not used:
            continue
        name, sha256, weights, local = FAMILIES[cls]
        text = "".join(sorted((used - set("\n\t\r")) | {" "}))
        data = base64.b64encode(subset_font(font_source(name, sha256), text)).decode()
        faces.append(
            f"@font-face{{font-family:'{local}';font-weight:{weights};"
            f"font-style:normal;src:url(data:font/woff2;base64,{data}) "
            "format('woff2');}"
        )
    return svg.replace("__FONT_FACES__", "".join(faces))


# Drawing helpers


def esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def num(value: float) -> str:
    """One decimal place, without a trailing .0."""
    text = f"{value:.1f}"
    return text[:-2] if text.endswith(".0") else text


def num4(value: float) -> str:
    return f"{value:.4f}".rstrip("0").rstrip(".")


def mono_width(chars: int, size: float, spacing: float = 0.0) -> float:
    """JetBrains Mono advances exactly 0.6 em; letter-spacing applies per glyph."""
    return chars * (size * 0.6 + spacing)


def gradient(kind: str, attrs: str, stops: list[tuple[str, str, str]]) -> list[str]:
    lines = [f"    <{kind} {attrs}>"]
    for offset, colour, opacity in stops:
        alpha = f' stop-opacity="{opacity}"' if opacity else ""
        lines.append(f'      <stop offset="{offset}" stop-color="{colour}"{alpha} />')
    return [*lines, f"    </{kind}>"]


RADIAL = 'cx="0.5" cy="0.5" r="0.5"'


def dot_paths(
    points: list[tuple[float, float, int]], styles: dict[int, tuple[float, float]], colour: str
) -> str:
    """Dots grouped by band, each band one path of round-capped stubs."""
    paths = []
    for band, (opacity, width) in styles.items():
        pts = sorted(((x, y) for x, y, b in points if b == band), key=lambda p: (round(p[1]), p[0]))
        if not pts:
            continue
        moves = []
        px = py = 0.0
        for x, y in pts:
            # "h.01", not "h0": some renderers drop zero-length subpaths.
            moves.append(f"m{num(x - px)} {num(y - py)}h.01")
            px, py = x + 0.01, y
        paths.append(
            f'<path d="M0 0{"".join(moves)}" fill="none" stroke="{colour}" '
            f'stroke-opacity="{opacity}" stroke-width="{width}" stroke-linecap="round" />'
        )
    return "".join(paths)


def keyframes(name: str, frames: list[tuple[float, str]]) -> str:
    """CSS keyframes from (fraction of the loop, declarations) pairs."""
    steps = "".join(f"{num(t * 100)}%{{{css}}}" for t, css in frames)
    return f"@keyframes {name}{{{steps}}}"


def steps_of(loop: float, points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """(seconds, value) pairs as (fraction of the loop, value), held flat at both ends."""
    frames = [(t / loop, v) for t, v in points]
    if frames[0][0] > 0:
        frames.insert(0, (0.0, frames[0][1]))
    if frames[-1][0] < 1:
        frames.append((1.0, frames[-1][1]))
    return frames


def opacity_track(name: str, loop: float, points: list[tuple[float, float]]) -> str:
    return keyframes(name, [(t, f"opacity:{num(v)}") for t, v in steps_of(loop, points)])


def anim(name: str, loop: float, timing: str = "linear") -> str:
    return f"animation:{name} {num(loop)}s {timing} infinite"


def ease(t: float, a: float, b: float) -> float:
    """0 before a, 1 after b, smoothstep between."""
    x = min(max((t - a) / (b - a), 0.0), 1.0)
    return x * x * (3 - 2 * x)


def chip_width(label: str) -> float:
    return mono_width(len(label), 10.5, 1.2) - 1.2 + 16


def chip(x: float, y: float, label: str, colour: str) -> str:
    """A mono label in a small outlined box; (x, y) is the box's top-left corner."""
    width = chip_width(label)
    return (
        f'<rect x="{num(x)}" y="{num(y)}" width="{num(width)}" height="20" rx="4" '
        f'fill="#0A0F18" fill-opacity="0.92" stroke="{colour}" stroke-opacity="0.45" />'
        f'<text class="mono" x="{num(x + width / 2)}" y="{num(y + 13.8)}" text-anchor="middle" '
        f'font-size="10.5" letter-spacing="1.2" fill="{colour}" '
        f'xml:space="preserve">{esc(label)}</text>'
    )


def tool_chip(x: float, cy: float, tool: str, label: str, colour: str) -> str:
    """A chip whose text starts with the tool's name in grey; (x, cy) is its left middle."""
    text = chip(x, cy - 10, " " * (len(tool) + 1) + label, colour)
    return text + (
        f'<text class="mono" x="{num(x + 8)}" y="{num(cy + 3.8)}" font-size="10.5" '
        f'letter-spacing="1.2" fill="{INK_3}">{tool}</text>'
    )


def pin(ax: float, ay: float, colour: str, ping: bool = False) -> str:
    """A leader's end: a dot on the object, and for the sealed header a ring that pings."""
    ring = (
        f'<circle class="ping" cx="{num(ax)}" cy="{num(ay)}" r="3" fill="none" '
        f'stroke="{colour}" stroke-width="1.1" opacity="0" />'
        if ping
        else ""
    )
    return f'<circle cx="{num(ax)}" cy="{num(ay)}" r="3" fill="{colour}" />{ring}'


def poly(points: list[Point]) -> str:
    return "M" + "L".join(f"{num(x)} {num(y)}" for x, y in points)


def cubic(p0: Point, p1: Point, p2: Point, p3: Point, steps: int = 60) -> list[Point]:
    pts = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1 - t
        pts.append(
            (
                mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0],
                mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1],
            )
        )
    return pts


def flow(spec: tuple, window: Point, loop: float) -> tuple[str, str]:
    """A faint path with three packets travelling along it, shown only in the window. At rest
    each packet sits at its share of the path."""
    cls, name, points, colour, first = spec
    d = poly(points)
    length = sum(math.dist(a, b) for a, b in itertools.pairwise(points))
    packets = "".join(
        f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="4.2" '
        f'stroke-linecap="round" stroke-dasharray="0.01 {num(length + 6)}" '
        f'stroke-dashoffset="{num(-length * rest)}" '
        f'style="animation:{name} 1.4s linear infinite;animation-delay:{num(-1.4 * rest)}s" />'
        for rest in (first, first + 0.32, first + 0.64)
    )
    a, b = window
    css = (
        f"@keyframes {name}{{from{{stroke-dashoffset:6}}to{{stroke-dashoffset:{num(-length)}}}}}"
        + opacity_track(cls, loop, [(0, 0), (a, 0), (a + 0.3, 1), (b - 0.3, 1), (b, 0)])
        + f".{cls}{{{anim(cls, loop)}}}"
    )
    path = (
        f'<path d="{d}" fill="none" stroke="{colour}" stroke-opacity="0.35" '
        'stroke-width="1.2" />'
    )
    return f'{path}<g class="{cls}">{packets}</g>', css


def chip_css(loop: float, windows: list[Point], ping: float) -> str:
    """Chips c1 to c3 brighten in turn over their windows; the ping on c3's pin fires at
    `ping` seconds."""
    css = []
    for k, (a, b) in enumerate(windows, 1):
        css.append(opacity_track(f"c{k}", loop, [(a, 0.45), (a + 0.4, 1), (b - 0.3, 1), (b, 0.45)]))
        css.append(f".c{k}{{{anim(f'c{k}', loop)}}}")
    at = ping / loop
    css.append(
        keyframes(
            "ping",
            [
                (0, "opacity:0;transform:scale(1)"),
                (at, "opacity:0;transform:scale(1)"),
                (at + 0.01, "opacity:.9;transform:scale(1)"),
                (at + 0.13, "opacity:0;transform:scale(5)"),
                (1, "opacity:0;transform:scale(5)"),
            ],
        )
    )
    css.append(
        ".c3 .ping{transform-box:fill-box;transform-origin:center;" + anim("ping", loop) + "}"
    )
    return "".join(css)


# The copy column


def starfield(free: list[tuple[float, float, float, float]]) -> tuple[list[str], list[str]]:
    """Background gradient and nebula defs, plus the body: base, glows and seeded stars."""
    rng = random.Random(STAR_SEED)
    stars = []
    tries = 0
    while len(stars) < STARS and tries < STARS * 50:
        tries += 1
        x, y = rng.uniform(8, 1192), rng.uniform(8, 392)
        if any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in free):
            continue
        radius = rng.choice([0.55, 0.6, 0.7, 0.8, 0.9, 1.0, 1.15])
        stars.append((x, y, radius, rng.uniform(0.18, 0.6)))
    twinkling = [
        f'<circle class="tw tw{i % 4}" cx="{num(x)}" cy="{num(y)}" r="{num(r + 0.25)}" '
        f'fill="#DDF2FF" opacity="{o + 0.25:.2f}" '
        f'style="animation-delay:-{rng.uniform(0, 6):.1f}s" />'
        for i, (x, y, r, o) in enumerate(stars[:TWINKLING])
    ]
    plain = "".join(
        f'<circle cx="{num(x)}" cy="{num(y)}" r="{num(r)}" opacity="{o:.2f}" />'
        for x, y, r, o in stars[TWINKLING:]
    )
    defs = [
        '    <linearGradient id="spaceBg" x1="0" y1="0" x2="0.35" y2="1">',
        '      <stop offset="0" stop-color="#081020" />',
        f'      <stop offset="0.55" stop-color="{BG}" />',
        '      <stop offset="1" stop-color="#0B1424" />',
        "    </linearGradient>",
        *gradient(
            "radialGradient",
            f'id="nebViolet" {RADIAL}',
            [("0", VIOLET_3, "0.4"), ("1", VIOLET_3, "0")],
        ),
        *gradient(
            "radialGradient",
            f'id="nebIndigo" {RADIAL}',
            [("0", "#3B4BB8", "0.3"), ("1", "#3B4BB8", "0")],
        ),
    ]
    sky = [
        '    <rect width="1200" height="400" fill="url(#spaceBg)" />',
        '    <ellipse cx="190" cy="-30" rx="520" ry="260" fill="url(#nebIndigo)" />',
        '    <ellipse cx="1000" cy="420" rx="560" ry="300" fill="url(#nebViolet)" opacity="0.5" />',
        f'    <g fill="#CFE6FF">{plain}</g>',
        f'    <g>{"".join(twinkling)}</g>',
    ]
    return defs, sky


# The mark: the door's wheel, four spokes with knobs inside the rim, its hub amber.
MARK_SPOKES = (-135.0, -45.0, 45.0, 135.0)


def mark_symbol() -> list[str]:
    knobs = []
    for d in MARK_SPOKES:
        a = math.radians(d)
        knobs.append(
            f'<path d="M32 32L{num(32 + 13 * math.cos(a))} {num(32 + 13 * math.sin(a))}" '
            'stroke="#F4F8FF" stroke-width="4" stroke-linecap="round" opacity="0.92" />'
            f'<circle cx="{num(32 + 14.5 * math.cos(a))}" cy="{num(32 + 14.5 * math.sin(a))}" '
            'r="3.6" fill="#F4F8FF" />'
        )
    return [
        *gradient(
            "linearGradient",
            'id="markG" x1="10" y1="10" x2="54" y2="54" gradientUnits="userSpaceOnUse"',
            [("0", VIOLET, ""), ("1", MINT, "")],
        ),
        '    <symbol id="mark" viewBox="0 0 64 64">'
        '<circle cx="32" cy="32" r="22" fill="none" stroke="url(#markG)" stroke-width="5" />'
        f'{"".join(knobs)}<circle cx="32" cy="32" r="5.2" fill="{AMBER}" /></symbol>',
    ]


def lockup() -> list[str]:
    return [
        f'  <rect x="48.5" y="38.5" width="33" height="33" rx="8" fill="{TILE}" '
        'stroke="#3B4A5F" stroke-width="1.2" />',
        '  <use href="#mark" x="49" y="39" width="32" height="32" />',
        f'  <text class="sans" x="94" y="52.5" font-size="15" font-weight="600" '
        f'fill="{INK}">{REPO}</text>',
        f'  <text class="sans" x="94" y="69.5" font-size="12" fill="{INK_3}">'
        "soakes · Ansible Vault helpers</text>",
    ]


def headline() -> tuple[list[str], list[str]]:
    """Two lines at 44px: line one with a highlighted word and an amber swash under it."""
    prefix, word, suffix, second = HEADLINE
    x = 46.0
    start = x + ADVANCE[prefix]
    end = start + ADVANCE[word]
    defs = [
        *gradient(
            "linearGradient",
            f'id="titleWhite" gradientUnits="userSpaceOnUse" x1="{num(x)}" y1="0" '
            f'x2="{num(x + ADVANCE[prefix + word + suffix])}" y2="0"',
            [("0", "#FFFFFF", ""), ("1", "#E4DFFF", "")],
        ),
        *gradient(
            "linearGradient",
            f'id="hl" gradientUnits="userSpaceOnUse" x1="{num(start)}" y1="0" '
            f'x2="{num(end)}" y2="0"',
            [("0", VIOLET_2, ""), ("0.5", "#F6F4FF", ""), ("1", AMBER, "")],
        ),
        *gradient(
            "linearGradient",
            f'id="title2" gradientUnits="userSpaceOnUse" x1="{num(x)}" y1="0" '
            f'x2="{num(x + ADVANCE[second])}" y2="0"',
            [("0", MINT_2, ""), ("0.55", MINT, ""), ("1", MINT_3, "")],
        ),
        *gradient(
            "linearGradient",
            'id="uline" x1="0" y1="0" x2="1" y2="0"',
            [("0", AMBER, "0.35"), ("0.5", AMBER, ""), ("1", AMBER, "0.5")],
        ),
    ]
    span = end - start
    els = [
        f'  <text class="sans" x="{num(x)}" y="160" font-size="44" font-weight="800" '
        'letter-spacing="-1.3" xml:space="preserve">'
        f'<tspan fill="url(#titleWhite)">{esc(prefix)}</tspan>'
        f'<tspan fill="url(#hl)">{esc(word)}</tspan>'
        f'<tspan fill="url(#titleWhite)">{esc(suffix)}</tspan></text>',
        f'  <path d="M{num(start + 2)} 172.5q{num(span * 0.5)} -6.5 {num(span - 6)} -1.5" '
        'fill="none" stroke="url(#uline)" stroke-width="2.6" stroke-linecap="round" />',
        f'  <text class="sans" x="{num(x)}" y="212" font-size="44" font-weight="800" '
        f'letter-spacing="-1.3" fill="url(#title2)">{esc(second)}</text>',
    ]
    return defs, els


def body(lines: list[list[tuple[str, bool]]]) -> list[str]:
    out = [f'  <text class="sans" font-size="15.5" fill="{INK_2}" xml:space="preserve">']
    for i, segments in enumerate(lines):
        spans = "".join(
            (
                f'<tspan class="mono" font-size="14" fill="{MINT_2}">{esc(text)}</tspan>'
                if mono
                else esc(text)
            )
            for text, mono in segments
        )
        out.append(f'    <tspan x="48" y="{254 + 23 * i}">{spans}</tspan>')
    out.append("  </text>")
    return out


def meta_row(labels: list[str]) -> str:
    x = 48.0
    parts = []
    for i, label in enumerate(labels):
        if i:
            parts.append(f'<circle cx="{num(x + 9)}" cy="318.3" r="2.1" fill="{AMBER}" />')
            x += 19
        parts.append(f'<text x="{num(x)}" y="322">{esc(label)}</text>')
        x += mono_width(len(label), 11.5, 1.5)
    return (
        f'  <g class="mono" font-size="11.5" letter-spacing="1.5" fill="{INK_3}">'
        f'{"".join(parts)}</g>'
    )


# The scene: a vault door. The wall is turned a little, its right side away from us, and the
# door is drawn in its own plane, a scale in x and an offset, which change as it swings on the
# hinge at its back right edge. Its edge is four stacked copies of the disc, which is as close
# to a cylinder as the eye can tell at this size.

LOOP = 10.0
WX, WY = 992.0, 200.0  # the opening's centre
VIEW = math.radians(16)
RO, R, RF, T = 110.0, 120.0, 152.0, 30.0  # opening, door, frame and the door's thickness
OPEN = 30.0  # degrees the door stands open at rest
SPOKES = (-135.0, -45.0, 45.0, 135.0)
HEADS = [110 + 20 * k for k in range(8)]  # bolt heads on the door's edge, degrees
BAND_W = (0.0, T / 4, T / 2, 3 * T / 4)
WHEEL_W = T + 9
BANDS = {0: (0.22, 1.6), 1: (0.38, 1.8), 2: (0.56, 1.95), 3: (0.8, 2.1)}
CHIP_X = 600.0
CHIP_Y = (90.0, 166.0, 236.0, 310.0)
LINE = "db_password: !vault |"
AVV = ("avv", "not a real secret")
AVS = ("avs", "••••••••••••")
HEADER = "$ANSIBLE_VAULT;1.1;AES256"


def swing(t: float) -> float:
    """How far open the door is t seconds into the loop, in degrees."""
    return OPEN * (ease(t, 2.0, 3.1) - ease(t, 7.0, 7.7))


def door_matrix(w: float, alpha: float) -> Point:
    """The door's plane at depth w, open alpha degrees, as (x scale, x offset)."""
    psi = VIEW + math.radians(alpha)
    return math.cos(psi), WX + R * math.cos(VIEW) - R * math.cos(psi) + w * math.sin(psi)


def plane(w: float, alpha: float = OPEN) -> str:
    a, e = door_matrix(w, alpha)
    return f"matrix({num4(a)} 0 0 1 {num(e)} {num(WY)})"


WALL = f"matrix({num4(math.cos(VIEW))} 0 0 1 {num(WX)} {num(WY)})"


def on_wall(u: float, v: float) -> Point:
    return WX + u * math.cos(VIEW), WY + v


def polar(r: float, degrees: float) -> Point:
    a = math.radians(degrees)
    return r * math.cos(a), r * math.sin(a)


def annulus(r0: float, r1: float) -> str:
    """A ring as one path, for fill-rule evenodd."""
    return "".join(
        f"M{num(-r)} 0A{num(r)} {num(r)} 0 1 0 {num(r)} 0A{num(r)} {num(r)} 0 1 0 {num(-r)} 0Z"
        for r in (r1, r0)
    )


def grid_dots(r0: float, r1: float, pitch: float) -> list[tuple[float, float, int]]:
    """Dots on a ring of the door or the frame, brighter towards the upper left, where the
    light comes from."""
    points = []
    steps = int(r1 / pitch) + 1
    for j in range(-steps, steps + 1):
        for i in range(-steps, steps + 1):
            u, v = (i + (j & 1) / 2) * pitch, j * pitch * 0.9
            if r0 <= math.hypot(u, v) <= r1:
                light = (-u - 0.8 * v) / (1.3 * r1)
                band = 0 if light < -0.35 else 1 if light < 0.05 else 2 if light < 0.4 else 3
                points.append((u, v, band))
    return points


def plane_class(name: str, w: float) -> tuple[str, str]:
    """A group whose transform follows the door's swing in the plane at depth w."""
    times = sorted({0.0, *(2.0 + 0.1 * k for k in range(12)), *(7.0 + 0.1 * k for k in range(8))})
    frames = []
    for t in times:
        a, e = door_matrix(w, swing(t))
        frames.append((t, f"transform:matrix({num4(a)},0,0,1,{num(e)},{num(WY)})"))
    css = keyframes(name, steps_of(LOOP, frames)) + f".{name}{{{anim(name, LOOP)}}}"
    return f'class="{name}" transform="{plane(w)}"', css


def wall_layer() -> str:
    """The frame round the opening, and the lit vault behind it."""
    dots = dot_paths(grid_dots(RO + 7, RF - 7, 9.0), BANDS, "#C6C0F0")
    rng = random.Random(7)
    motes = []
    while len(motes) < 70:
        u, v = rng.uniform(-RO, -RO * 0.35), rng.uniform(-RO, RO)
        if math.hypot(u, v) < RO - 6:
            motes.append((u, v, rng.randrange(3)))
    specks = dot_paths(motes, {0: (0.35, 1.6), 1: (0.6, 2.0), 2: (0.9, 2.4)}, "#F4FFFA")
    return (
        f'<g transform="{WALL}">'
        f'<path d="{annulus(RO, RF)}" fill="url(#jamb)" fill-rule="evenodd" />{dots}'
        f'<circle r="{num(RF)}" fill="none" stroke="{VIOLET}" stroke-opacity="0.4" '
        'stroke-width="1.3" />'
        f'<circle r="{num(RF - 9)}" fill="none" stroke="{VIOLET}" stroke-opacity="0.16" '
        'stroke-width="1" />'
        f'<circle r="{num(RO)}" fill="url(#inside)" />'
        f'<circle class="lit" r="{num(RO)}" fill="url(#insideHot)" />'
        f'<g class="lit">{specks}</g>'
        f'<circle r="{num(RO)}" fill="none" stroke="{MINT_2}" stroke-opacity="0.7" '
        'stroke-width="1.4" /></g>'
    )


def light_layer() -> str:
    """The glow and soft beams that spill out of the opening while the door stands open."""
    sx, sy = on_wall(-RO + 18, 0)
    beams = []
    for k, (dy, spread, op) in enumerate(((-70, 26, 0.16), (-10, 34, 0.22), (55, 28, 0.14))):
        far_x, far_y = sx - 250 - 20 * k, sy + dy
        beams.append(
            f'<path d="M{num(sx)} {num(sy + dy * 0.32 - 8)}L{num(far_x)} {num(far_y - spread)}'
            f'L{num(far_x)} {num(far_y + spread)}L{num(sx)} {num(sy + dy * 0.32 + 8)}Z" '
            f'fill="url(#ray)" opacity="{op}" />'
        )
    return (
        f'<g class="lit"><ellipse cx="{num(sx - 20)}" cy="{num(sy)}" rx="140" ry="170" '
        f'fill="url(#bloom)" />{"".join(beams)}</g>'
    )


def door_layer() -> tuple[str, str]:
    """The door's edge with its bolt heads, its face, and the wheel."""
    css = []
    parts = []
    for k, w in enumerate(BAND_W):
        attrs, kf = plane_class(f"dw{k}", w)
        css.append(kf)
        heads = ""
        if k == 2:
            heads = "".join(
                f'<ellipse cx="{num(x)}" cy="{num(y)}" rx="6" ry="8.5" fill="url(#head)" '
                f'stroke="{MINT_2}" stroke-opacity="0.35" stroke-width="0.8" />'
                for x, y in (polar(R, d) for d in HEADS)
            )
        shade = "#1B2046" if k == 0 else "#151A3A"
        parts.append(
            f'<g {attrs}><circle r="{num(R)}" fill="{shade}" stroke="#2B3266" '
            f'stroke-width="1" />{heads}</g>'
        )
    attrs, kf = plane_class("dface", T)
    css.append(kf)
    rivets = "".join(
        f'<circle cx="{num(x)}" cy="{num(y)}" r="2.6" fill="{VIOLET_2}" fill-opacity="0.6" />'
        for x, y in (polar(R - 27, 15 + 30 * k) for k in range(12))
    )
    dots = dot_paths(grid_dots(38, R - 36, 9.5), BANDS, "#DAD5FF")
    parts.append(
        f'<g {attrs}><circle r="{num(R)}" fill="url(#doorFace)" />{dots}{rivets}'
        f'<circle r="{num(R * 0.6)}" fill="none" stroke="{VIOLET}" stroke-opacity="0.3" '
        'stroke-width="1.2" />'
        f'<path d="{annulus(R - 17, R)}" fill="url(#rim)" fill-rule="evenodd" />'
        f'<circle r="{num(R - 17)}" fill="none" stroke="#04060E" stroke-opacity="0.7" '
        'stroke-width="2" />'
        f'<circle class="flash" r="{num(R - 8)}" fill="none" stroke="{VIOLET_2}" '
        'stroke-width="6" opacity="0" /></g>'
    )
    attrs, kf = plane_class("dwheel", WHEEL_W)
    css.append(kf)
    parts.append(f"<g {attrs}>{wheel()}</g>")
    return "".join(parts), "".join(css)


def wheel() -> str:
    """Four spokes with knobs round a hub with a lit keyhole; the spokes turn in the door's
    plane."""
    spokes, shadow = [], []
    for d in SPOKES:
        x, y = polar(72, d)
        line = f'd="M0 0L{num(x)} {num(y)}"'
        shadow.append(
            f'<path {line} stroke="#000" stroke-opacity="0.5" stroke-width="13" '
            'stroke-linecap="round" transform="translate(-5 7)" />'
        )
        spokes.append(
            f'<path {line} stroke="url(#spoke)" stroke-width="8" stroke-linecap="round" />'
            f'<circle cx="{num(x)}" cy="{num(y)}" r="9.5" fill="url(#knob)" />'
        )
    hub = (
        '<circle r="28" fill="url(#hub)" stroke="url(#rim)" stroke-width="4" />'
        '<circle r="17" fill="url(#keyGlow)" />'
        f'<circle cy="-3.5" r="5" fill="{MINT_2}" />'
        f'<path d="M-2.6 -1.5h5.2l2 11h-9.2z" fill="{MINT_2}" />'
    )
    return f'<g class="wheel">{"".join(shadow)}{"".join(spokes)}</g>{hub}'


def hinges() -> str:
    """Two knuckles on the hinge line."""
    hx = WX + R * math.cos(VIEW)
    return "".join(
        f'<rect x="{num(hx - 7)}" y="{num(WY + v - 20)}" width="14" height="40" rx="6" '
        f'fill="url(#knuckle)" stroke="{VIOLET}" stroke-opacity="0.5" stroke-width="1" />'
        for v in (-70.0, 70.0)
    )


def labels_layer() -> tuple[str, str]:
    """The line in the file and the header avs writes, pinned to the frame; what avv prints
    and what avs takes, at the ends of the streams."""
    out = [
        f'<g class="c1">{tool_chip(CHIP_X, CHIP_Y[1], *AVV, MINT)}</g>',
        f'<g class="c2">{tool_chip(CHIP_X, CHIP_Y[2], *AVS, AMBER)}</g>',
    ]
    for k, label, degrees in ((0, LINE, 232), (3, HEADER, 128)):
        cy, right = CHIP_Y[k], CHIP_X + chip_width(label)
        ax, ay = on_wall(*polar(RF - 12, degrees))
        out.append(
            f'<g class="c{k}"><path d="M{num(right)} {num(cy)}H{num(ax - 4)}" fill="none" '
            f'stroke="{VIOLET_2}" stroke-opacity="0.5" />{pin(ax, ay, VIOLET_2, k == 3)}'
            f"{chip(CHIP_X, cy - 10, label, VIOLET_2)}</g>"
        )
    return "".join(out), chip_css(LOOP, [(3.2, 5.8), (5.2, 7.6), (7.6, 9.9)], 7.8)


def streams_layer() -> tuple[str, str]:
    """Plaintext leaves the opening for avv's chip; the new value goes in from avs's."""
    seam_out, seam_in = on_wall(-RO + 14, -14), on_wall(-RO + 14, 16)
    out_end = (CHIP_X + chip_width(" ".join(AVV)) + 4, CHIP_Y[1])
    in_start = (CHIP_X + chip_width(" ".join(AVS)) + 4, CHIP_Y[2])
    out_pts = cubic(
        seam_out, (seam_out[0] - 90, seam_out[1]), (out_end[0] + 60, out_end[1]), out_end
    )
    in_pts = cubic(
        in_start, (in_start[0] + 60, in_start[1]), (seam_in[0] - 90, seam_in[1]), seam_in
    )
    out_els, out_css = flow(("so", "po", out_pts, MINT_2, 0.1), (3.0, 5.5), LOOP)
    in_els, in_css = flow(("si", "pi", in_pts, AMBER, 0.22), (5.4, 7.1), LOOP)
    return out_els + in_els, out_css + in_css


def motion_css() -> str:
    """The wheel turns before the door opens and after it shuts; the light follows the door;
    the rim flashes as it seats."""
    turns = [(0.9, 0.0), (1.9, 90.0), (7.8, 90.0), (8.6, 0.0)]
    light = [(0.0, 0.0), (2.1, 0.0), (3.0, 1.0), (7.0, 1.0), (7.6, 0.0)]
    flash = [(0.0, 0.0), (7.65, 0.0), (7.75, 0.9), (8.5, 0.0)]
    rotate = [(t, f"transform:rotate({num(v)}deg)") for t, v in steps_of(LOOP, turns)]
    return (
        keyframes("wheel", rotate)
        + opacity_track("lit", LOOP, light)
        + opacity_track("flash", LOOP, flash)
        + ".wheel{transform-box:view-box;transform-origin:0 0;"
        + f"{anim('wheel', LOOP, 'ease-in-out')}}}"
        + f".lit{{{anim('lit', LOOP)}}}.flash{{{anim('flash', LOOP)}}}"
    )


def scene_defs() -> list[str]:
    return [
        *gradient(
            "radialGradient",
            f'id="aura" {RADIAL}',
            [("0", VIOLET_3, "0.38"), ("0.6", VIOLET_3, "0.1"), ("1", VIOLET_3, "0")],
        ),
        *gradient(
            "radialGradient",
            f'id="bloom" {RADIAL}',
            [("0", MINT, "0.36"), ("0.45", MINT, "0.1"), ("1", MINT, "0")],
        ),
        *gradient(
            "linearGradient",
            'id="ray" x1="1" y1="0" x2="0" y2="0"',
            [("0", MINT_2, "0.9"), ("1", MINT_2, "0")],
        ),
        *gradient(
            "linearGradient",
            'id="rim" x1="0" y1="0" x2="1" y2="1"',
            [("0", VIOLET_2, ""), ("0.45", VIOLET, ""), ("1", VIOLET_3, "")],
        ),
        *gradient(
            "radialGradient",
            f'id="inside" {RADIAL}',
            [("0", "#0B3A33", ""), ("0.75", "#06201F", ""), ("1", "#041418", "")],
        ),
        *gradient(
            "radialGradient",
            'id="insideHot" cx="0.16" cy="0.5" r="0.62"',
            [
                ("0", "#F6FFFB", ""),
                ("0.22", MINT_2, ""),
                ("0.5", MINT, "0.8"),
                ("1", MINT_3, "0.15"),
            ],
        ),
        *gradient(
            "linearGradient",
            'id="jamb" x1="0" y1="0" x2="1" y2="1"',
            [("0", "#161C3A", ""), ("0.55", "#0B1022", ""), ("1", "#070A16", "")],
        ),
        *gradient(
            "radialGradient",
            'id="doorFace" cx="0.3" cy="0.3" r="0.85"',
            [("0", "#1B2348", ""), ("0.6", "#0F152E", ""), ("1", "#0A0E20", "")],
        ),
        *gradient(
            "radialGradient",
            'id="head" cx="0.35" cy="0.35" r="0.75"',
            [("0", "#E8E4FF", ""), ("0.6", "#8E84D8", ""), ("1", "#4A4290", "")],
        ),
        *gradient(
            "linearGradient",
            'id="knuckle" x1="0" y1="0" x2="1" y2="0"',
            [("0", "#3A4180", ""), ("0.4", "#9A93E0", ""), ("1", "#2A2F60", "")],
        ),
        *gradient(
            "linearGradient",
            'id="spoke" x1="0" y1="0" x2="1" y2="1"',
            [("0", "#EEEBFF", ""), ("1", "#6D66B5", "")],
        ),
        *gradient(
            "radialGradient",
            'id="knob" cx="0.35" cy="0.35" r="0.7"',
            [("0", "#FFFFFF", ""), ("0.5", "#CFC9F5", ""), ("1", "#5C55A0", "")],
        ),
        *gradient(
            "radialGradient",
            'id="hub" cx="0.4" cy="0.35" r="0.7"',
            [("0", "#252E58", ""), ("1", "#0B1020", "")],
        ),
        *gradient(
            "radialGradient",
            f'id="keyGlow" {RADIAL}',
            [("0", MINT, "0.75"), ("0.5", MINT, "0.2"), ("1", MINT, "0")],
        ),
    ]


def scene() -> tuple[str, str]:
    door, door_css = door_layer()
    labels, label_css = labels_layer()
    streams, stream_css = streams_layer()
    els = "".join(
        [
            f'<ellipse cx="{num(WX)}" cy="{num(WY)}" rx="340" ry="235" fill="url(#aura)" />',
            wall_layer(),
            light_layer(),
            door,
            hinges(),
            streams,
            labels,
        ]
    )
    return els, motion_css() + door_css + label_css + stream_css


# Assembly


def build_svg() -> str:
    els, css = scene()
    free = (CHIP_X - 6, WY - RF - 14, WX + RF + 30, WY + RF + 14)
    star_defs, star_body = starfield([COPY_BOX, free])
    head_defs, head_els = headline()
    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 400" width="960" '
        'height="320" role="img" aria-labelledby="title desc">',
        f'  <title id="title">{esc(TITLE)}</title>',
        f'  <desc id="desc">{esc(DESC)}</desc>',
        "",
        "  <defs>",
        "    <style>",
        "      /* Inter and JetBrains Mono, SIL Open Font License 1.1, subset to the glyphs used "
        "here. */",
        "      __FONT_FACES__",
        f"      {FONT_CSS}",
        f"      {TWINKLE_CSS}",
        f"      {css}",
        "      @media (prefers-reduced-motion: reduce){",
        "        *{animation:none !important}",
        "      }",
        "    </style>",
        *star_defs,
        *mark_symbol(),
        *head_defs,
        *scene_defs(),
        '    <clipPath id="frame"><rect x="1" y="1" width="1198" height="398" rx="20" />'
        "</clipPath>",
        "  </defs>",
        "",
        '  <g clip-path="url(#frame)">',
        *star_body,
        f"    {els}",
        "  </g>",
        '  <rect x="0.75" y="0.75" width="1198.5" height="398.5" rx="20" fill="none" '
        'stroke="#1A2638" stroke-width="1.5" />',
        "",
        "  <!-- Left: brand and headline -->",
        *lockup(),
        "",
        *head_els,
        *body(BODY),
        meta_row(META),
        "</svg>",
    ]
    return "\n".join(lines) + "\n"


# The social card is the hero recomposed for 1280x640 and frozen at its rest frame. GitHub has
# no API for social previews, so it's uploaded by hand under Settings > General.
SVG_NS = "http://www.w3.org/2000/svg"
CHROME_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "google-chrome",
    "chromium",
    "chromium-browser",
)


def svg_tag(name: str) -> str:
    return f"{{{SVG_NS}}}{name}"


def split_hero(hero: str) -> tuple[ET.Element, list[ET.Element], list[ET.Element], list]:
    """The hero's root, its nebulae, its scene and its copy column."""
    root = ET.fromstring(hero)
    children = list(root)
    frame = next(c for c in children if c.get("clip-path") == "url(#frame)")
    # Everything after the clipped group, bar the frame's outline, is the copy column.
    copy_els = [
        c
        for c in children[children.index(frame) + 1 :]
        if not (c.tag == svg_tag("rect") and c.get("fill") == "none")
    ]
    background = list(frame)
    nebulae = [c for c in background[1:3] if c.tag == svg_tag("ellipse")]
    # The scene follows the base, the two nebulae and the two star groups.
    return root, nebulae, background[5:], copy_els


def card_stars(width: int, height: int) -> ET.Element:
    """A seeded starfield for the card, clear of the copy column."""
    rng = random.Random(STAR_SEED)
    stars = ET.Element(svg_tag("g"), {"fill": "#CFE6FF"})
    placed = 0
    while placed < 150:
        x, y = rng.uniform(6, width - 6), rng.uniform(6, height - 6)
        if 40 <= x <= 680 and 110 <= y <= 530:
            continue
        placed += 1
        radius = rng.choice([0.6, 0.7, 0.8, 0.9, 1.0, 1.2])
        opacity = f"{rng.uniform(0.2, 0.65):.2f}"
        ET.SubElement(
            stars,
            svg_tag("circle"),
            {"cx": num(x), "cy": num(y), "r": num(radius), "opacity": opacity},
        )
    return stars


def build_social_svg(hero: str, width: int, height: int) -> str:
    """The hero's copy column on the left and its scene on the right, scaled to fill the card."""
    ET.register_namespace("", SVG_NS)
    root, nebulae, scene_els, copy_els = split_hero(hero)
    defs = root.find(svg_tag("defs"))
    style = defs.find(svg_tag("style"))
    style.text = (style.text or "") + "  *{animation:none !important}\n    "
    card = ET.Element(
        svg_tag("svg"),
        {
            "viewBox": f"0 0 {width} {height}",
            "width": str(width),
            "height": str(height),
            "role": "img",
            "aria-labelledby": "title desc",
        },
    )
    card.extend([root.find(svg_tag("title")), root.find(svg_tag("desc")), defs])
    ET.SubElement(
        card, svg_tag("rect"), {"width": str(width), "height": str(height), "fill": "url(#spaceBg)"}
    )
    glow = ET.SubElement(
        card, svg_tag("g"), {"transform": f"scale({width / 1200:.4f} {height / 400:.4f})"}
    )
    glow.extend(nebulae)
    card.append(card_stars(width, height))
    scale = 1.04
    at = f"translate({num(width - 12 - 1200 * scale)} {num((height - 400 * scale) / 2 + 6)})"
    ET.SubElement(card, svg_tag("g"), {"transform": f"{at} scale({scale})"}).extend(scene_els)
    scale, margin = 1.2, 60
    at = f"translate({num(margin - 46 * scale)} {num((height - 300 * scale) / 2 - 30 * scale - 8)})"
    ET.SubElement(card, svg_tag("g"), {"transform": f"{at} scale({scale})"}).extend(copy_els)
    footer = ET.SubElement(
        card,
        svg_tag("text"),
        {
            "class": "mono",
            "x": str(margin),
            "y": str(height - 44),
            "font-size": "15",
            "letter-spacing": "1.5",
            "fill": INK_3,
        },
    )
    footer.text = f"github.com/soakes/{REPO}"
    return ET.tostring(card, encoding="unicode") + "\n"


def render_png(svg_path: Path, png_path: Path, width: int, height: int) -> None:
    """Screenshot an SVG in headless Chrome, which renders the embedded fonts exactly."""
    chrome = os.environ.get("CHROME") or next(
        (c for c in CHROME_CANDIDATES if Path(c).exists() or shutil.which(c)), None
    )
    if not chrome:
        raise SystemExit("the social card needs Chrome or Chromium to render; set CHROME")
    with tempfile.TemporaryDirectory() as profile:
        subprocess.run(
            [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                f"--user-data-dir={profile}",
                f"--window-size={width},{height}",
                f"--screenshot={png_path}",
                svg_path.resolve().as_uri(),
            ],
            check=True,
            capture_output=True,
        )


def main() -> None:
    hero = build_svg()
    svg = with_fonts(hero)
    if "https://" in svg or "http://" in svg.replace(SVG_NS, ""):
        raise SystemExit("external reference found in the hero SVG")
    ET.fromstring(svg)
    HERO.parent.mkdir(parents=True, exist_ok=True)
    HERO.write_text(svg, encoding="utf-8")
    print(f"Wrote {HERO.relative_to(ROOT)} ({len(svg.encode()) / 1024:.1f} KiB)")
    card = with_fonts(build_social_svg(hero, 1280, 640))
    ET.fromstring(card)
    with tempfile.TemporaryDirectory() as tmp:
        card_svg = Path(tmp) / "card.svg"
        card_svg.write_text(card, encoding="utf-8")
        render_png(card_svg, SOCIAL_CARD, 1280, 640)
    print(f"Wrote {SOCIAL_CARD.relative_to(ROOT)} (1280x640)")


if __name__ == "__main__":
    main()
