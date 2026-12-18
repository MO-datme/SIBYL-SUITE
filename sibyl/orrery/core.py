"""Gilded Orrery core: positions of the Sun, Moon and planets, the orrery layout and the daily sky reading.

A line-by-line Python port of the Gilded Orrery package's ``orrery-core.js`` (version 1.0.0). No Qt, no I/O.
That JavaScript file is the source of truth: keep the maths identical to it, and keep ``tests/test_orrery.py``
passing with the package's expected values.

Longitudes are ecliptic, equinox of date (tropical zodiac). Planets use JPL's "Keplerian elements for approximate
positions" (Standish, valid 1800-2050); the Moon uses a short series. Checked by the package author against
astronomy-engine for 2000-2049: every body within 0.3 degrees. Times are UTC epoch milliseconds.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

DEG = math.pi / 180
AU_KM = 149597870.7
LIGHT_SECONDS_PER_AU = 499.004784
VS = "\uFE0E"  # text-presentation selector: stops symbols rendering as emoji

PLANETS = ["mercury", "venus", "earth", "mars", "jupiter", "saturn", "uranus", "neptune"]
SKY_BODIES = ["sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn", "uranus", "neptune"]

# J2000 mean elements + rates per Julian century: [a AU, e, L deg, L rate, perihelion longitude deg, rate]. Never edit.
ELEMENTS = {
    "mercury": (0.38709927, 0.20563593, 252.25032350, 149472.67411175, 77.45779628, 0.16047689),
    "venus": (0.72333566, 0.00677672, 181.97909950, 58517.81538729, 131.60246718, 0.00268329),
    "earth": (1.00000261, 0.01671123, 100.46457166, 35999.37244981, 102.93768193, 0.32327364),
    "mars": (1.52371034, 0.09339410, -4.55343205, 19140.30268499, -23.94362959, 0.44441088),
    "jupiter": (5.20288700, 0.04838624, 34.39644051, 3034.74612775, 14.72847983, 0.21252668),
    "saturn": (9.53667594, 0.05386179, 49.95424423, 1222.49362201, 92.59887831, -0.41897216),
    "uranus": (19.18916464, 0.04725744, 313.23810451, 428.48202785, 170.95427630, 0.40805281),
    "neptune": (30.06992276, 0.00859048, -55.12002969, 218.45945325, 44.96476227, -0.32241464),
}


@dataclass(frozen=True)
class Body:
    name: str
    short: str
    latin: str
    symbol: str
    sprite: str
    lore: str


BODIES = {
    "sun": Body("The Sun", "Sun", "Sol", "\u2609", "sun.png",
                "Gold, Sunday and the sign of Leo. The heart of the heavens and giver of light."),
    "moon": Body("The Moon", "Moon", "Luna", "\u263D", "moon.png",
                 "Silver, Monday and the sign of Cancer. Ruler of tides, dreams and change."),
    "mercury": Body("Mercury", "Mercury", "Mercurius", "\u263F", "mercury.png",
                    "Quicksilver and Wednesday. Messenger of the gods, patron of speech and trade."),
    "venus": Body("Venus", "Venus", "Venus", "\u2640", "venus.png",
                  "Copper and Friday. The morning and evening star, lady of love and beauty."),
    "earth": Body("Earth", "Earth", "Terra", "\u2641", "earth.png",
                  "The ground beneath the spheres, placed at the centre of the old cosmos."),
    "mars": Body("Mars", "Mars", "Mars", "\u2642", "mars.png",
                 "Iron and Tuesday. The red wanderer, ruler of war, will and courage."),
    "jupiter": Body("Jupiter", "Jupiter", "Iupiter", "\u2643", "jupiter.png",
                    "Tin and Thursday. The great benefic, giver of fortune and growth."),
    "saturn": Body("Saturn", "Saturn", "Saturnus", "\u2644", "saturn.png",
                   "Lead and Saturday. The outermost of the old planets, lord of time and limits."),
    "uranus": Body("Uranus", "Uranus", "Uranus", "\u26E2", "uranus.png",
                   "Unknown to the ancients. First seen as a planet by William Herschel in 1781."),
    "neptune": Body("Neptune", "Neptune", "Neptunus", "\u2646", "neptune.png",
                    "Unknown to the ancients. Found in 1846 from its pull on Uranus."),
}


@dataclass(frozen=True)
class Sign:
    index: int  # 0 Aries ... 11 Pisces
    glyph: str  # includes U+FE0E
    name: str


SIGNS = [Sign(i, g + VS, n) for i, (g, n) in enumerate([
    ("\u2648", "Aries"), ("\u2649", "Taurus"), ("\u264A", "Gemini"), ("\u264B", "Cancer"),
    ("\u264C", "Leo"), ("\u264D", "Virgo"), ("\u264E", "Libra"), ("\u264F", "Scorpio"),
    ("\u2650", "Sagittarius"), ("\u2651", "Capricorn"), ("\u2652", "Aquarius"), ("\u2653", "Pisces")])]

SIGN_THEMES = [
    "courage, fresh starts and action", "steadiness, comfort and the senses", "curiosity, talk and connection",
    "home, feeling and care", "pride, play and self-expression", "craft, detail and health",
    "balance, partnership and fairness", "depth, intensity and change", "adventure, faith and wide horizons",
    "ambition, structure and patience", "ideas, community and independence", "dreams, compassion and intuition",
]

BODY_KEYWORDS = {
    "sun": "vitality", "moon": "feelings", "mercury": "thinking", "venus": "love", "mars": "drive",
    "jupiter": "luck", "saturn": "discipline", "uranus": "sudden change", "neptune": "dreams",
}

ASPECTS = [
    (0, "conjunct", "blend into one, and both grow stronger."),
    (60, "sextile", "work together: an easy opening worth taking."),
    (90, "square", "clash: friction that pushes for change."),
    (120, "trine", "flow together with little effort."),
    (180, "opposite", "pull against each other: two needs to balance."),
]
ORB_LIGHTS, ORB_PLANETS = 8, 6

PHASE_LORE = {
    "New moon": "a time to begin", "Waxing crescent": "a time to set intentions",
    "First quarter": "a time to act", "Waxing gibbous": "a time to refine",
    "Full moon": "a time of culmination and release", "Waning gibbous": "a time to share what you have learned",
    "Last quarter": "a time to let go", "Waning crescent": "a time to rest",
}

# Orrery layout in a 720 x 720 design space centred on (360, 360). Sprite sizes are px at a 900 px orrery.
LAYOUT = {
    "designSize": 720,
    "referenceContainerPx": 900,
    "ringRadius": {"mercury": 124, "venus": 150, "earth": 176, "mars": 202, "jupiter": 228, "saturn": 255,
                   "uranus": 281, "neptune": 304},
    "spritePx": {"sun": 317, "mercury": 48, "venus": 52, "earth": 54, "moon": 22, "mars": 50, "jupiter": 70,
                 "saturn": 102, "uranus": 60, "neptune": 58},
    "sunGlowPx": 470,
    "moonOffset": 38,
    "zodiacGlyphRadius": 347,
    "zodiacOuterRingRadius": 360,
    "zodiacInnerRingRadius": 334,
    "shadowInset": {"saturn": 0.30, "uranus": 0.25, "default": 0.05},
    "inner": {"base": 160, "perAU": 140 / 1.524, "spriteScale": 1.1, "sunPx": 342, "sunGlowPx": 505, "moonOffset": 44},
}

PALETTE = {
    "sky": "#0B1020", "panel": "#141B2E", "gold": "#C9A24A", "orbitInk": "#8C7A4E",
    "parchment": "#EFE6D2", "parchmentDim": "#A89F8A", "vermilion": "#C8452D", "lapis": "#2E5AAC",
}


# ------------------------------------------------------------------ maths
def norm(d: float) -> float:
    return ((d % 360) + 360) % 360


def julian_day(ms: float) -> float:
    return ms / 86400000 + 2440587.5


def _helio(key: str, T: float) -> dict:
    a, e, L0, Lr, w0, wr = ELEMENTS[key]
    L, w = L0 + Lr * T, w0 + wr * T
    M = norm(L - w) * DEG
    E = M
    for _ in range(10):
        E = E - (E - e * math.sin(E) - M) / (1 - e * math.cos(E))
    nu = 2 * math.atan2(math.sqrt(1 + e) * math.sin(E / 2), math.sqrt(1 - e) * math.cos(E / 2))
    r = a * (1 - e * math.cos(E))
    lon = norm(nu / DEG + w)
    return {"a": a, "r": r, "lon": lon, "x": r * math.cos(lon * DEG), "y": r * math.sin(lon * DEG)}


def _moon_position(d: float) -> tuple[float, float]:
    """Geocentric ecliptic longitude of the Moon (deg) and distance (km); d = days since J2000."""
    L = norm(218.316 + 13.176396 * d)
    M = norm(134.963 + 13.064993 * d) * DEG
    Ms = norm(357.529 + 0.98560028 * d) * DEG
    D = norm(297.850 + 12.190749 * d) * DEG
    F = norm(93.272 + 13.229350 * d) * DEG
    lon = (L + 6.289 * math.sin(M) + 1.274 * math.sin(2 * D - M) + 0.658 * math.sin(2 * D)
           + 0.214 * math.sin(2 * M) - 0.186 * math.sin(Ms) - 0.114 * math.sin(2 * F))
    km = 385001 - 20905 * math.cos(M) - 3699 * math.cos(2 * D - M) - 2956 * math.cos(2 * D)
    return norm(lon), km


def phase_name(elong: float) -> str:
    if elong < 22.5 or elong >= 337.5:
        return "New moon"
    for limit, name in ((67.5, "Waxing crescent"), (112.5, "First quarter"), (157.5, "Waxing gibbous"),
                        (202.5, "Full moon"), (247.5, "Waning gibbous"), (292.5, "Last quarter")):
        if elong < limit:
            return name
    return "Waning crescent"


def sign_of(lon: float) -> Sign:
    return SIGNS[int(norm(lon) // 30)]


def _precession(T: float) -> float:
    """General precession in longitude since J2000 (deg): moves J2000 longitudes to the equinox of date."""
    return 1.396971 * T + 0.0003086 * T * T


def _geocentric(T: float) -> tuple[dict, dict]:
    H, P = {}, _precession(T)
    for k in PLANETS:
        h = _helio(k, T)
        h["lon"] = norm(h["lon"] + P)
        h["x"], h["y"] = h["r"] * math.cos(h["lon"] * DEG), h["r"] * math.sin(h["lon"] * DEG)
        H[k] = h
    E = H["earth"]
    g = {"sun": norm(E["lon"] + 180)}
    for k in PLANETS:
        if k != "earth":
            g[k] = norm(math.atan2(H[k]["y"] - E["y"], H[k]["x"] - E["x"]) / DEG)
    return H, g


# ------------------------------------------------------------------ 1. sky
@dataclass
class Sky:
    time_ms: float
    jd: float
    bodies: dict = field(default_factory=dict)  # key -> dict, same keys as the JS (camelCase kept)


def compute_sky(ms: float) -> Sky:
    """Everything about the sky at one moment (UTC epoch milliseconds). See the package's DATA_CONTRACT.md."""
    jd = julian_day(ms)
    d = jd - 2451545
    T = d / 36525
    H, G = _geocentric(T)
    _, G_next = _geocentric(T + 1 / 36525)
    E = H["earth"]
    moon_lon, moon_km = _moon_position(d)
    elong = norm(moon_lon - G["sun"])
    sun_dist = math.hypot(E["x"], E["y"])
    b: dict[str, dict] = {
        "sun": {"key": "sun", "geoLon": G["sun"], "sign": sign_of(G["sun"]), "distanceFromEarthAU": sun_dist,
                "lightSeconds": sun_dist * LIGHT_SECONDS_PER_AU, "retrograde": False},
        "moon": {"key": "moon", "geoLon": moon_lon, "sign": sign_of(moon_lon), "distanceFromEarthKm": moon_km,
                 "distanceFromEarthAU": moon_km / AU_KM, "lightSeconds": moon_km / 299792.458,
                 "elongation": elong, "illumination": (1 - math.cos(elong * DEG)) / 2,
                 "phase": phase_name(elong), "retrograde": False},
    }
    for k in PLANETS:
        p = H[k]
        body = {"key": k, "helioLon": p["lon"], "helioR": p["r"], "a": p["a"], "x": p["x"], "y": p["y"]}
        if k != "earth":
            de = math.hypot(p["x"] - E["x"], p["y"] - E["y"])
            dl = G_next[k] - G[k]
            if dl > 180:
                dl -= 360
            if dl < -180:
                dl += 360
            body.update(geoLon=G[k], sign=sign_of(G[k]), distanceFromEarthAU=de,
                        lightSeconds=de * LIGHT_SECONDS_PER_AU, retrograde=dl < 0)
        b[k] = body
    return Sky(ms, jd, b)


# ------------------------------------------------------------------ 2. layout
@dataclass
class Item:
    key: str
    x: float
    y: float
    size_px: float
    sprite: str
    shadow_angle_deg: float | None  # CSS linear-gradient angle (0 = towards the top, clockwise); None for the Sun
    shadow_inset: float
    label: str | None
    label_below_px: float = 0.0     # from the sprite centre to the label's centre


@dataclass
class Layout:
    container_px: float
    sun_glow_px: float
    items: list[Item]
    orbits: list[tuple[str, float]]               # (key, radius px), centred on the container
    zodiac: list[tuple[str, str, float, float]]   # (glyph, name, x, y)


def layout_orrery(sky: Sky, view: str = "whole", container_px: float = 900) -> Layout:
    inner = view == "inner"
    u = container_px / LAYOUT["designSize"]
    s = container_px / LAYOUT["referenceContainerPx"]
    c = LAYOUT["designSize"] / 2
    IN = LAYOUT["inner"]
    visible = ["mercury", "venus", "earth", "mars"] if inner else PLANETS
    sprite_scale = IN["spriteScale"] if inner else 1

    def R(k):
        return IN["base"] + IN["perAU"] * sky.bodies[k]["a"] if inner else LAYOUT["ringRadius"][k]

    pos = {}
    for k in visible:
        r, L = R(k), sky.bodies[k]["helioLon"] * DEG
        pos[k] = (c + r * math.cos(L), c - r * math.sin(L))
    mo, mL = (IN["moonOffset"] if inner else LAYOUT["moonOffset"]), sky.bodies["moon"]["geoLon"] * DEG
    pos["moon"] = (pos["earth"][0] + mo * math.cos(mL), pos["earth"][1] - mo * math.sin(mL))

    def shade(lon):
        return norm(90 - lon)

    def below(k):
        half = 28 if k == "saturn" else LAYOUT["spritePx"][k] / 2
        return half * sprite_scale * s + 13 * max(0.6, s)

    items = [Item("sun", c * u, c * u, (IN["sunPx"] if inner else LAYOUT["spritePx"]["sun"]) * s,
                  BODIES["sun"].sprite, None, 0, None)]
    for k in visible:
        items.append(Item(k, pos[k][0] * u, pos[k][1] * u, LAYOUT["spritePx"][k] * sprite_scale * s,
                          BODIES[k].sprite, shade(sky.bodies[k]["helioLon"]),
                          LAYOUT["shadowInset"].get(k, LAYOUT["shadowInset"]["default"]), BODIES[k].name.upper(),
                          below(k)))
        if k == "earth":
            items.append(Item("moon", pos["moon"][0] * u, pos["moon"][1] * u,
                              LAYOUT["spritePx"]["moon"] * sprite_scale * s, BODIES["moon"].sprite,
                              shade(sky.bodies["earth"]["helioLon"]), LAYOUT["shadowInset"]["default"], None))
    orbits = [(k, R(k) * u) for k in visible]
    zodiac = []
    for i, sg in enumerate(SIGNS):
        L = (i * 30 + 15) * DEG
        zodiac.append((sg.glyph, sg.name, (c + LAYOUT["zodiacGlyphRadius"] * math.cos(L)) * u,
                       (c - LAYOUT["zodiacGlyphRadius"] * math.sin(L)) * u))
    return Layout(container_px, (IN["sunGlowPx"] if inner else LAYOUT["sunGlowPx"]) * s, items, orbits, zodiac)


# ------------------------------------------------------------------ 3. horoscope
@dataclass
class Aspect:
    a: str
    b: str
    type: str
    orb: float
    title: str
    glyphs: str
    text: str


@dataclass
class Horoscope:
    sun: dict
    moon: dict
    retrograde: list[str]
    retro_line: str
    aspects: list[Aspect]
    top_aspects: list[Aspect]
    reading: list[str]
    disclaimer: str


DISCLAIMER = ("Positions are calculated live. The readings are traditional astrological lore, offered for "
              "reflection rather than prediction.")


def _cap(t: str) -> str:
    return t[:1].upper() + t[1:]


def horoscope(sky: Sky, my_sign: int | None = None) -> Horoscope:
    """Today's sky readings: traditional lore for reflection, not prediction."""
    B = sky.bodies
    sun_sign, moon_sign, phase = B["sun"]["sign"], B["moon"]["sign"], B["moon"]["phase"]
    aspects = []
    for i, a in enumerate(SKY_BODIES):
        for b in SKY_BODIES[i + 1:]:
            sep = abs(B[a]["geoLon"] - B[b]["geoLon"])
            if sep > 180:
                sep = 360 - sep
            lim = ORB_LIGHTS if a in ("sun", "moon") else ORB_PLANETS
            for angle, name, meaning in ASPECTS:
                orb = abs(sep - angle)
                if orb <= lim:
                    aspects.append(Aspect(a, b, name, orb, f"{BODIES[a].short} {name} {BODIES[b].short}",
                                          f"{BODIES[a].symbol}{VS} {BODIES[b].symbol}{VS}",
                                          f"{_cap(BODY_KEYWORDS[a])} and {BODY_KEYWORDS[b]} {meaning}"))
    aspects.sort(key=lambda x: x.orb)  # stable, like the JS sort

    retro = [BODIES[k].short for k in ("mercury", "venus", "mars", "jupiter", "saturn", "uranus", "neptune")
             if B[k]["retrograde"]]
    if retro:
        who = (", ".join(retro[:-1]) + " and " + retro[-1] + " are") if len(retro) > 1 else retro[0] + " is"
        retro_line = who + " retrograde: in the old lore, a time to review rather than begin."
    else:
        retro_line = "No planet is retrograde: the old lore calls this a clear road forward."

    reading = []
    if my_sign is not None:
        in_mine = [k for k in SKY_BODIES if B[k]["sign"].index == my_sign]
        if in_mine:
            names = ", ".join("the " + BODIES[k].short if k in ("sun", "moon") else BODIES[k].short for k in in_mine)
            reading.append(f"Passing through your sign: {names}. Their themes of "
                           f"{' and '.join(BODY_KEYWORDS[k] for k in in_mine)} are close to you today.")
        md = (moon_sign.index - my_sign + 12) % 12
        if md == 0:
            line = "The Moon is in your sign: feelings run near the surface, and it is a good day to put yourself first."
        elif md == 6:
            line = "The Moon is opposite your sign: other people mirror you back today, so listen before you answer."
        elif md in (4, 8):
            line = "The Moon is in a sign of your element: an easy, flowing day for you."
        elif md in (3, 9):
            line = "The Moon squares your sign: expect a little friction, and use it to get something moving."
        elif md in (2, 10):
            line = "The Moon sextiles your sign: small chances open if you reach for them."
        else:
            line = "The Moon is in a quiet angle to your sign: a day for steady, ordinary work."
        reading.append(line)
        reading.append(f"Your sign carries {SIGN_THEMES[my_sign]}; with the Moon in {moon_sign.name}, lean into "
                       f"{SIGN_THEMES[moon_sign.index].split(',')[0]}.")

    return Horoscope(
        sun={"sign": sun_sign, "line": f"The Sun is in {sun_sign.name}",
             "lore": f"A season of {SIGN_THEMES[sun_sign.index]}."},
        moon={"sign": moon_sign, "phase": phase, "line": f"The Moon is in {moon_sign.name}, {phase.lower()}",
              "lore": f"Moods lean toward {SIGN_THEMES[moon_sign.index]}. The {phase.lower()} is {PHASE_LORE[phase]}."},
        retrograde=retro, retro_line=retro_line, aspects=aspects, top_aspects=aspects[:5], reading=reading,
        disclaimer=DISCLAIMER)


# ------------------------------------------------------------------ formatting
def format_au(au: float) -> str:
    return f"{au:.2f} AU \u00B7 {round(au * AU_KM / 1e6):,}m km"


def format_light(sec: float) -> str:
    if sec < 60:
        return f"{sec:.1f} seconds"
    if sec < 3600:
        return f"{round(sec / 60)} minutes"
    return f"{sec / 3600:.1f} hours"


def info_rows(sky: Sky, key: str) -> list[tuple[str, str]]:
    """(label, value) rows for the selected-body panel."""
    B = sky.bodies
    if key == "sun":
        return [("Distance from Earth", format_au(B["sun"]["distanceFromEarthAU"])),
                ("Light reaches Earth in", format_light(B["sun"]["lightSeconds"])),
                ("Sun is in the sign of", B["sun"]["sign"].name)]
    if key == "moon":
        m = B["moon"]
        return [("Distance from Earth", f"{round(m['distanceFromEarthKm']):,} km"), ("Phase", m["phase"]),
                ("Lit", f"{round(m['illumination'] * 100)}%"), ("Moon is in the sign of", m["sign"].name)]
    if key == "earth":
        return [("Distance from the Sun", format_au(B["earth"]["helioR"])),
                ("Sun appears in", B["sun"]["sign"].name), ("Moon phase tonight", B["moon"]["phase"])]
    p = B[key]
    return [("Distance from Earth", format_au(p["distanceFromEarthAU"])),
            ("Distance from the Sun", format_au(p["helioR"])),
            ("Light from it takes", format_light(p["lightSeconds"])),
            ("Seen from Earth, in", p["sign"].name + (" (retrograde)" if p["retrograde"] else ""))]
