#!/usr/bin/env python3
"""THE GLOBAL LEDGER — one page summing up the world news of
Thursday 3 December 2026. Draws a 1024x1024 newspaper page with a
stdlib-only raster engine (supersampled x4, nonzero-winding glyph
fill from the subsetted OFL outlines in fontdata.py) and writes
entry.png. Deterministic: no clocks, no randomness, no network.
"""
import os
import struct
import sys
import zlib

# The grader runs this file as `python3 -P -s <dir>/main.py`, and -P
# keeps the script's own directory off sys.path, so a plain
# `from fontdata import ...` fails there. Add this file's directory
# explicitly so the sibling module resolves under any cwd/flags.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fontdata import FONTS

SS = 4                      # supersample factor
PW = 1024                   # final page width/height (px)
W = PW * SS
H = PW * SS

# ---------------------------------------------------------------- palette
PAPER = (238, 231, 213)
PAPER_DK = (224, 213, 186)
INK = (21, 27, 41)
NAVY = (26, 46, 88)
TEAL = (13, 92, 94)
TEAL_DK = (8, 62, 64)
TEAL_LT = (120, 178, 176)
RUST = (172, 74, 32)
GREY = (96, 94, 88)
LAND = (172, 174, 143)
SEA = (211, 204, 182)
WHITE = (250, 248, 240)
SKY = (203, 216, 208)
SKY2 = (188, 204, 196)

FB = bytearray(bytes(PAPER) * (W * H))
CLIP = [0, 0, W, H]         # current clip rect in device px


def S(v):
    """final-page px -> device px"""
    return int(round(v * SS))


def set_clip(x, y, w, h):
    CLIP[0] = max(0, S(x))
    CLIP[1] = max(0, S(y))
    CLIP[2] = min(W, S(x + w))
    CLIP[3] = min(H, S(y + h))


def full_clip():
    CLIP[0], CLIP[1], CLIP[2], CLIP[3] = 0, 0, W, H


def fill_rect(x, y, w, h, col):
    x0 = max(S(x), CLIP[0])
    y0 = max(S(y), CLIP[1])
    x1 = min(S(x + w), CLIP[2])
    y1 = min(S(y + h), CLIP[3])
    if x1 <= x0 or y1 <= y0:
        return
    row = bytes(col) * (x1 - x0)
    n = len(row)
    for yy in range(y0, y1):
        off = (yy * W + x0) * 3
        FB[off:off + n] = row


def fill_poly(pts, col):
    fill_polys([pts], col)


def fill_polys(polys, col):
    """Nonzero-winding scanline fill over ALL contours at once (this is
    what keeps glyph counters — O, a, e, 8 — open). Points in final px."""
    dps = []
    ys = []
    for pts in polys:
        if len(pts) < 3:
            continue
        dp = [(px * SS, py * SS) for (px, py) in pts]
        dps.append(dp)
        ys.extend(p[1] for p in dp)
    if not dps:
        return
    y0 = max(int(min(ys)), CLIP[1])
    y1 = min(int(max(ys)) + 1, CLIP[3])
    if y1 <= y0:
        return
    edges = []
    for dp in dps:
        n = len(dp)
        for i in range(n):
            ax, ay = dp[i]
            bx, by = dp[(i + 1) % n]
            if ay != by:
                edges.append((ax, ay, bx, by))
    if not edges:
        return
    cb = bytes(col)
    for yy in range(y0, y1):
        yc = yy + 0.5
        hits = []
        for (ax, ay, bx, by) in edges:
            if (ay <= yc < by) or (by <= yc < ay):
                xint = ax + (yc - ay) * (bx - ax) / (by - ay)
                hits.append((xint, 1 if by > ay else -1))
        if len(hits) < 2:
            continue
        hits.sort()
        wind = 0
        for i in range(len(hits) - 1):
            wind += hits[i][1]
            if wind != 0:
                xa = max(int(hits[i][0]), CLIP[0])
                xb = min(int(hits[i + 1][0]) + 1, CLIP[2])
                if xb > xa:
                    row = cb * (xb - xa)
                    off = (yy * W + xa) * 3
                    FB[off:off + len(row)] = row


def fill_circle(cx, cy, r, col):
    cxd, cyd, rd = S(cx), S(cy), S(r)
    y0 = max(cyd - rd, CLIP[1])
    y1 = min(cyd + rd + 1, CLIP[3])
    cb = bytes(col)
    r2 = rd * rd
    for yy in range(y0, y1):
        dy = yy - cyd
        rem = r2 - dy * dy
        if rem < 0:
            continue
        dx = int(rem ** 0.5)
        xa = max(cxd - dx, CLIP[0])
        xb = min(cxd + dx + 1, CLIP[2])
        if xb > xa:
            row = cb * (xb - xa)
            off = (yy * W + xa) * 3
            FB[off:off + len(row)] = row


def line(xa, ya, xb, yb, wdt, col):
    """Thick line as a quad."""
    dx, dy = xb - xa, yb - ya
    ln = (dx * dx + dy * dy) ** 0.5
    if ln == 0:
        return
    nx, ny = -dy / ln * wdt / 2, dx / ln * wdt / 2
    fill_poly([(xa + nx, ya + ny), (xb + nx, yb + ny),
               (xb - nx, yb - ny), (xa - nx, ya - ny)], col)


def polyline(pts, wdt, col):
    for i in range(len(pts) - 1):
        line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], wdt, col)
        fill_circle(pts[i][0], pts[i][1], wdt / 2, col)
    fill_circle(pts[-1][0], pts[-1][1], wdt / 2, col)


# ---------------------------------------------------------------- text
_glyph_cache = {}


def _glyph_polys(font, ch, cap_px):
    key = (font, ch, int(cap_px * 4))
    got = _glyph_cache.get(key)
    if got is not None:
        return got
    fd = FONTS[font]
    adv, contours = fd["glyphs"].get(ch, fd["glyphs"][" "])
    scale = (cap_px / fd["cap"]) * SS
    polys = []
    for c in contours:
        pts = []
        for i in range(0, len(c), 2):
            pts.append((c[i] * scale, -c[i + 1] * scale))
        if len(pts) >= 3:
            polys.append(pts)
    out = (adv * cap_px / fd["cap"], polys)
    _glyph_cache[key] = out
    return out


def text_width(s, font, cap_px, spacing=0.0):
    fd = FONTS[font]
    tot = 0.0
    for ch in s:
        adv = fd["glyphs"].get(ch, fd["glyphs"][" "])[0]
        tot += adv * cap_px / fd["cap"] + spacing
    return tot - (spacing if s else 0.0)


def draw_text(x, y_top, cap_px, s, col, font, spacing=0.0, align="l"):
    """Draw s with cap height cap_px (final px); y_top = top of caps."""
    w = text_width(s, font, cap_px, spacing)
    if align == "c":
        x = x - w / 2
    elif align == "r":
        x = x - w
    cx = x
    base = y_top + cap_px
    for ch in s:
        adv, polys = _glyph_polys(font, ch, cap_px)
        fill_polys([[(cx + px / SS, base + py / SS) for (px, py) in pts]
                    for pts in polys], col)
        cx += adv + spacing
    return cx


def wrap_text(s, font, cap_px, max_w, spacing=0.0):
    words = s.split()
    lines = []
    cur = ""
    for wd in words:
        trial = (cur + " " + wd) if cur else wd
        if text_width(trial, font, cap_px, spacing) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def fit_size(s, font, cap_px, max_w, spacing=0.0, floor=5.0):
    size = cap_px
    while size > floor and text_width(s, font, size, spacing) > max_w:
        size -= 0.25
    return size


# ---------------------------------------------------------------- shapes
def figure(x, y, h, col, pose="stand"):
    """Simple readable person: (x, y) = feet centre, h = height (final px).
    Poses: stand, shake_r (right arm out), hold (both arms up front),
    swing (cricket bat pose drawn by caller), point."""
    head_r = h * 0.085
    head_cy = y - h + head_r
    fill_circle(x, head_cy, head_r, col)
    neck_y = head_cy + head_r * 0.8
    hip_y = y - h * 0.48
    sh_y = neck_y + h * 0.05
    # torso
    fill_poly([(x - h * 0.11, sh_y), (x + h * 0.11, sh_y),
               (x + h * 0.09, hip_y), (x - h * 0.09, hip_y)], col)
    # legs (slight stance)
    lw = h * 0.055
    fill_poly([(x - h * 0.085, hip_y), (x - h * 0.01, hip_y),
               (x - h * 0.03, y), (x - h * 0.11, y)], col)
    fill_poly([(x + h * 0.01, hip_y), (x + h * 0.085, hip_y),
               (x + h * 0.115, y), (x + h * 0.035, y)], col)
    aw = h * 0.045  # arm half width
    if pose == "stand":
        # arms down, ending near the thigh, slight elbow bend
        fill_poly([(x - h * 0.11, sh_y), (x - h * 0.065, sh_y),
                   (x - h * 0.13, y - h * 0.52), (x - h * 0.165, y - h * 0.50)], col)
        fill_poly([(x + h * 0.065, sh_y), (x + h * 0.11, sh_y),
                   (x + h * 0.165, y - h * 0.50), (x + h * 0.13, y - h * 0.52)], col)
    elif pose == "shake_r":
        fill_poly([(x - h * 0.11, sh_y), (x - h * 0.065, sh_y),
                   (x - h * 0.13, y - h * 0.52), (x - h * 0.165, y - h * 0.50)], col)
        # right arm reaches out and down-forward to a handshake
        fill_poly([(x + h * 0.06, sh_y + h * 0.01), (x + h * 0.11, sh_y + h * 0.05),
                   (x + h * 0.30, y - h * 0.44), (x + h * 0.27, y - h * 0.38)], col)
    elif pose == "shake_l":
        fill_poly([(x + h * 0.065, sh_y), (x + h * 0.11, sh_y),
                   (x + h * 0.165, y - h * 0.50), (x + h * 0.13, y - h * 0.52)], col)
        fill_poly([(x - h * 0.11, sh_y + h * 0.05), (x - h * 0.06, sh_y + h * 0.01),
                   (x - h * 0.27, y - h * 0.38), (x - h * 0.30, y - h * 0.44)], col)
    elif pose == "hold":
        # both arms bent up in front, holding something at chest height
        fill_poly([(x - h * 0.11, sh_y), (x - h * 0.06, sh_y),
                   (x - h * 0.02, y - h * 0.60), (x - h * 0.07, y - h * 0.63)], col)
        fill_poly([(x + h * 0.06, sh_y), (x + h * 0.11, sh_y),
                   (x + h * 0.07, y - h * 0.63), (x + h * 0.02, y - h * 0.60)], col)
    return


def chip(x, y, label, col):
    """Certainty chip: small filled label, returns width used."""
    w = text_width(label, "arimo_b", 6.2, 0.4) + 7
    fill_rect(x, y, w, 10.5, col)
    draw_text(x + 3.5, y + 2.1, 6.2, label, WHITE, "arimo_b", 0.4)
    return w


CHIP_COL = {"OFFICIAL": TEAL_DK, "CONFIRMED": NAVY,
            "REPORTED": (110, 96, 74), "CLAIM": RUST}

# Per-region accent colours, in REGIONS order. Each story's number
# badge, place line, map pin and region-bar segment share its region's
# colour, so a reader can trace a story across the page by colour.
REGION_COLORS = [
    (34, 62, 110),    # NORTH AMERICA — indigo navy
    (172, 84, 44),    # LATIN AMERICA — terracotta
    (104, 88, 140),   # EUROPE — dusty violet
    (88, 104, 118),   # RUSSIA–UKRAINE — slate
    (106, 116, 52),   # AFRICA — olive
    (150, 108, 40),   # MIDDLE EAST — bronze
    (13, 92, 94),     # SOUTH ASIA — the house teal
    (176, 40, 44),    # EAST ASIA — crimson
    (44, 116, 74),    # SOUTHEAST ASIA — green
    (44, 110, 158),   # OCEANIA — bright blue
]


def region_color_map():
    """Region name -> accent colour, matched by REGIONS order (names
    and order travel together in translated builds too)."""
    return {name: REGION_COLORS[i % len(REGION_COLORS)]
            for i, (name, _n) in enumerate(REGIONS)}

# Furniture strings (a translated companion build may swap this dict).
TEXT = {
    "nameplate": "THE GLOBAL LEDGER",
    "folio_l": "VOL. I · No. 3",
    "folio_r": "PRICE: ONE DAY",
    "date": "THURSDAY 3 DECEMBER 2026",
    "timeline_l1": "THE DAY",
    "timeline_l2": "WORLDWIDE",
    "why": "WHY IT MATTERS",
    "sources": "SOURCES: ",
    "briefs_head": "ALSO ON THURSDAY",
    "briefs_more": "— 27 MORE STORIES",
    "briefs_note": "BRIEFS ARE WIRE REPORTS: REPORTED UNLESS TAGGED",
    "brief_default_cert": "REPORTED",
    "map_label": "STORY LOCATOR",
    "datecheck": "DATE CHECK — LEFT OUT AS OTHER DAYS' NEWS",
    "stories_total": "40 STORIES",
    "footer": "CERTAINTY — OFFICIAL: ON THE RECORD · CONFIRMED: TWO OR "
              "MORE WIRES AGREE · REPORTED: WIRES CARRY IT, UNVERIFIED · "
              "CLAIM: ONE PARTY'S SAY-SO · DRAWN ENTIRELY BY PROGRAM",
    "seats": "SEATS",
    "for_women": "FOR WOMEN",
    "trial": "TRIAL",
}

# ---------------------------------------------------------------- content
# (num, region, place, category, headline, summary, why, source, certainty)
HEROES = [
    (1, "NORTH AMERICA", "OMAHA, NEBRASKA", "BUSINESS · OBITUARY",
     "Warren Buffett, the Oracle of Omaha, dies at 96",
     "The world's most closely watched investor has died at 96, closing a "
     "six-decade run that turned Berkshire Hathaway into a trillion-dollar "
     "empire and made an annual meeting in Omaha a pilgrimage for savers.",
     "An era of patient, folksy capitalism ends with him.",
     "Jagran Josh · NZ Daily Telegraph", "CONFIRMED"),
    (2, "EAST ASIA", "BEIJING", "DIPLOMACY",
     "Xi hosts Kim over tea and pledges 'steadfast support'",
     "Kim Jong Un's first formal state visit to China ended with tea, a "
     "red carpet and a promise of deeper cooperation, as Beijing and "
     "Pyongyang tightened ties in full view of Washington.",
     "Pyongyang's biggest lifeline is also its oldest alliance.",
     "Kyodo · AP", "CONFIRMED"),
    (3, "SOUTH ASIA", "NEW DELHI", "POLITICS",
     "India votes to expand parliament to 850 seats",
     "The Lok Sabha passed the delimitation and women's reservation "
     "bills with 363 votes: the house grows from 790 to 850 members and "
     "a third of all seats are reserved for women.",
     "The first redrawing of India's democracy in 50 years.",
     "Lok Sabha", "OFFICIAL"),
]

# (num, region, place, headline, fact, source, certainty, scene key)
CARDS = [
    (4, "MIDDLE EAST", "JERUSALEM",
     "Eisenkot near a coalition, then an ally balks",
     "The former army chief said he was close to forming a government; "
     "a partner's late doubt left the deal hours from done.",
     "AFP", "REPORTED", "govt"),
    (5, "MIDDLE EAST", "STRAIT OF HORMUZ",
     "Oil tops $95 as US–Iran clashes flare at the strait",
     "Brent rose a third straight day to $95.80 as tanker traffic "
     "threaded a waterway carrying a fifth of world oil.",
     "Markets wires", "REPORTED", "hormuz"),
    (6, "SOUTH ASIA", "KATHMANDU",
     "Nepal declares 3,915 dead from August's floods",
     "Kathmandu formally recognised 3,915 of the 5,285 people missing "
     "since August's catastrophic flash flood as dead.",
     "Kyodo", "OFFICIAL", "nepal"),
    (7, "NORTH AMERICA", "LOS ANGELES",
     "Life-threatening floods hit southern California",
     "Extreme rainfall brought floods and mudslides; emergency "
     "warnings covered the coast as the storm came ashore.",
     "AFP", "REPORTED", "storm"),
    (8, "EUROPE", "PARIS",
     "Europe's industrial giants team up on AI",
     "Eight giants — Airbus, ASML, Mistral among them — committed to "
     "joint AI projects worth up to EUR 150bn a year by 2035.",
     "Paris wires", "REPORTED", "ai"),
    (9, "OCEANIA", "CANBERRA",
     "Marsh's 105 stuns England in T20 finale",
     "Marsh hit 105 off 58 balls as Australia won by 33 runs; "
     "England, bundled out for 131, still take the series 3–2.",
     "AFP", "CONFIRMED", "cricket"),
    (10, "NORTH AMERICA", "WASHINGTON",
     "Senate votes: victims may sue for Epstein files",
     "The Senate passed a bill letting states and victims sue for "
     "release of the Epstein files; it now goes to President Trump.",
     "AP", "CONFIRMED", "senate"),
    (11, "RUSSIA–UKRAINE", "KYIV · KHARKIV",
     "Daytime Russian strikes kill at least 24",
     "Strikes on the two cities killed at least 24 people and injured "
     "dozens, officials said, in one of the week's heaviest barrages.",
     "Paris wires", "REPORTED", "strikes"),
    (12, "AFRICA", "KINSHASA",
     "First Ebola vaccine doses given in Congo trial",
     "Trial doses against the Bundibugyo strain were given as the "
     "outbreak passed 12,000 cases and 6,000 deaths.",
     "PANA · UN", "REPORTED", "ebola"),
    (13, "LATIN AMERICA", "PORT-AU-PRINCE",
     "Haiti opens a hospital the gangs could not stop",
     "A new public hospital opened in the capital — a rare civic "
     "victory in a country where 1.5 million are displaced.",
     "Wires", "REPORTED", "haiti"),
]

# (num, region, text, source, certainty) — briefs carry the wire's word,
# so REPORTED is the honest default; OFFICIAL only where the source is
# the announcing body itself (Oxford's own Word of the Year, the UN).
BRIEFS = [
    (14, "NORTH AMERICA", "NEW JERSEY — Gunman killed two children and a police officer, then died in a gunfight.", "AP", "REPORTED"),
    (15, "NORTH AMERICA", "LOS ANGELES — A wildlife crossing, among the world's largest, opened over a freeway.", "Wires", "REPORTED"),
    (16, "NORTH AMERICA", "OTTAWA — Canada said an AI-enabled cyberattack breached its foreign-affairs portal.", "Wires", "REPORTED"),
    (17, "NORTH AMERICA", "NEW YORK — Salesforce fell 11% after hours on a revenue forecast that missed expectations.", "Markets", "REPORTED"),
    (18, "LATIN AMERICA", "MEXICO — Bombs shook the north-central states as a cartel turf war raged.", "Wires", "REPORTED"),
    (19, "LATIN AMERICA", "ASUNCIÓN — Paraguay arrested a former first lady in its bank-collapse investigation.", "Wires", "REPORTED"),
    (20, "LATIN AMERICA", "BRASÍLIA — Lula named his vice-president as Brazil's security minister.", "Wires", "REPORTED"),
    (21, "EUROPE", "PARIS — Macron told Trump 'not to interfere' in France's 2027 election.", "Wires", "REPORTED"),
    (22, "EUROPE", "PARIS — France logged a record 237 local West Nile cases in 2026, nearly four times 2025.", "Paris wires", "REPORTED"),
    (23, "EUROPE", "OXFORD — 'Slopaganda', AI-made propaganda, is Oxford's Word of the Year 2026.", "Oxford", "OFFICIAL"),
    (24, "EUROPE", "VATICAN — The Pope confirmed the excommunication of the SSPX bishops.", "Wires", "REPORTED"),
    (25, "RUSSIA–UKRAINE", "ZAPORIZHZHIA — Russia sought a local truce to fix the nuclear plant's power line.", "Wires", "REPORTED"),
    (26, "RUSSIA–UKRAINE", "KYIV — Zelenskyy met the US forces chief in Europe, warning of new strikes.", "Wires", "REPORTED"),
    (27, "EUROPE", "INDIAN OCEAN — An EU naval force boarded a Russian shadow-fleet vessel.", "Wires", "REPORTED"),
    (28, "AFRICA", "DAKAR — Over 100 feared dead as a Senegal migrant boat sank off Mauritania.", "IOM", "REPORTED"),
    (29, "AFRICA", "KHARTOUM — A Western coalition condemned Sudan's surge in drone strikes.", "PANA", "REPORTED"),
    (30, "AFRICA", "KAMPALA — Uganda's mRNA Ebola trial, Africa's first, has 224 volunteers.", "Wires", "REPORTED"),
    (31, "MIDDLE EAST", "WASHINGTON — Trump made Syria eligible for US military aid.", "AP", "REPORTED"),
    (32, "MIDDLE EAST", "CASPIAN SEA — An Iranian cargo ship sank; 11 crew are missing.", "Wires", "REPORTED"),
    (33, "MIDDLE EAST", "GENEVA — The UN rights chief urged accountability for Israeli 'crimes against humanity' in Lebanon.", "UN", "OFFICIAL"),
    (34, "SOUTH ASIA", "MUMBAI — Sensex fell 852 points to 83,630; Nifty 25,670, a second daily fall.", "Markets", "REPORTED"),
    (35, "SOUTH ASIA", "MUMBAI — Tata Sons put Rs 11,500 crore into Air India after a Rs 22,238 crore loss.", "Wires", "REPORTED"),
    (36, "SOUTH ASIA", "KARACHI — A collapsed building's death toll reached 16.", "Wires", "REPORTED"),
    (37, "SOUTH ASIA", "DHAKA — Sheikh Hasina 'will be arrested if she returns', an aide to Bangladesh's PM said.", "Wires", "REPORTED"),
    (38, "SOUTH ASIA", "NAGPUR — Punjab and Mumbai made 582, a men's T20 record; Abhishek hit 140.", "Sport", "REPORTED"),
    (39, "SOUTH ASIA", "HOCKEY — India's women beat China 3–1 for a fourth Asian Champions Trophy.", "Sport", "REPORTED"),
    (40, "EAST ASIA", "TOKYO — Katayama and Bessent to talk Thursday night; yen steady at 161.48.", "Kyodo", "REPORTED"),
    (41, "EAST ASIA", "BEIJING — China ran East China Sea air patrols 'in response to Japan'.", "Kyodo", "REPORTED"),
    (42, "SOUTHEAST ASIA", "BANGKOK — Thaksin's lèse-majesté acquittal was upheld.", "AP", "REPORTED"),
    (43, "SOUTHEAST ASIA", "KUALA LUMPUR — A drug bust netted 22, military officers among them.", "Wires", "REPORTED"),
    (44, "SOUTHEAST ASIA", "JAKARTA — Indonesia's ex-police chief snubbed a disciplinary hearing.", "Wires", "REPORTED"),
    (45, "OCEANIA", "CANBERRA — Wrestler Bronson Reed died aged 38.", "WWE", "REPORTED"),
]

REGIONS = [("NORTH AMERICA", 6), ("LATIN AMERICA", 3), ("EUROPE", 5),
           ("RUSSIA–UKRAINE", 3), ("AFRICA", 4), ("MIDDLE EAST", 4),
           ("SOUTH ASIA", 7), ("EAST ASIA", 3), ("SOUTHEAST ASIA", 3),
           ("OCEANIA", 2)]
DROP_BRIEFS = {17, 19, 24, 33, 37}   # trimmed for space; counts above match

STATS = [("96", "YEARS OF WARREN BUFFETT"),
         ("$95.80", "BRENT CRUDE, A BARREL"),
         ("−852", "SENSEX POINTS TODAY"),
         ("850", "SEATS IN INDIA'S NEW HOUSE"),
         ("3,915", "NEPAL FLOOD DEAD DECLARED"),
         ("¥161.48", "YEN TO THE DOLLAR")]

# The day's stops, westward around the world. An earlier draft put a
# clock time on each stop, but those times were daypart guesses with
# no source behind them — none of the wires gave an hour for these
# events — so the page no longer prints times it cannot stand over.
# What remains is the order and the event, both of which are sourced.
TIMELINE = [("TOKYO", "yen steadies at ¥161.48"),
            ("KATHMANDU", "flood toll declared"),
            ("BEIJING", "Xi hosts Kim over tea"),
            ("NEW DELHI", "parliament bills pass"),
            ("PARIS", "AI giants summit"),
            ("JERUSALEM", "coalition nears"),
            ("WASHINGTON", "Senate votes"),
            ("LOS ANGELES", "storm warnings")]

DATE_CHECK = [
    "Vietnam commutes thousands of death sentences — 2 DEC",
    "UK summons Russian envoy over Kyiv shrapnel — 1 DEC",
    "Korea scrambles jets at Russian ADIZ entry — 1 DEC",
    "Taiwan's nine-in-one local elections — 28 NOV",
]

# ------------------------------------------------------------- world map
# Coarse hand-drawn continent polygons, (lon, lat) pairs.
MAP_POLYS = [
    # North America
    [(-168, 66), (-158, 71), (-140, 70), (-125, 71), (-110, 68), (-95, 69),
     (-85, 66), (-80, 62), (-78, 58), (-82, 55), (-88, 52), (-92, 50),
     (-89, 47), (-84, 46), (-76, 44), (-70, 42), (-72, 40), (-75, 38),
     (-76, 35), (-80, 32), (-81, 26), (-84, 22), (-87, 21), (-90, 20),
     (-94, 18), (-97, 16), (-102, 18), (-105, 22), (-108, 26), (-110, 29),
     (-114, 31), (-117, 33), (-121, 36), (-124, 42), (-124, 47), (-130, 54),
     (-140, 60), (-152, 60), (-162, 62)],
    # Greenland
    [(-45, 60), (-30, 68), (-22, 70), (-20, 76), (-28, 80), (-45, 80),
     (-58, 76), (-55, 70), (-52, 62)],
    # South America
    [(-78, 8), (-72, 11), (-64, 10), (-55, 6), (-50, 0), (-44, -3),
     (-38, -6), (-39, -12), (-41, -20), (-48, -26), (-54, -32), (-58, -36),
     (-62, -39), (-65, -42), (-67, -47), (-68, -52), (-71, -54), (-73, -48),
     (-73, -40), (-72, -32), (-70, -22), (-70, -18), (-75, -15), (-79, -8),
     (-80, -4), (-79, 2)],
    # Africa
    [(-6, 35), (0, 36), (10, 37), (11, 34), (20, 32), (30, 31), (34, 28),
     (35, 24), (37, 20), (39, 15), (43, 12), (48, 11), (51, 12), (48, 5),
     (42, -2), (40, -10), (39, -18), (36, -24), (33, -27), (28, -32),
     (20, -35), (17, -32), (15, -27), (13, -18), (12, -10), (10, -4),
     (9, 0), (9, 4), (6, 4), (-2, 5), (-8, 5), (-13, 8), (-17, 12),
     (-17, 16), (-16, 21), (-15, 25), (-13, 28), (-10, 31)],
    # Europe
    [(-9, 43), (-2, 44), (0, 46), (-1, 49), (2, 51), (5, 53), (8, 54),
     (8, 57), (10, 59), (5, 59), (5, 61), (10, 63), (14, 66), (18, 69),
     (25, 71), (31, 70), (35, 66), (32, 60), (28, 59), (24, 58), (21, 57),
     (19, 55), (18, 56), (21, 60), (23, 63), (21, 64), (18, 61), (17, 59),
     (16, 57), (13, 55), (14, 54), (18, 51), (20, 50), (23, 50), (26, 48),
     (28, 46), (29, 44), (28, 42), (26, 41), (23, 40), (22, 37), (19, 40),
     (16, 40), (15, 42), (13, 44), (10, 44), (8, 44), (6, 43), (3, 42),
     (0, 40), (-1, 38), (-2, 37), (-6, 36), (-9, 37), (-9, 39), (-9, 43)],
    # Britain
    [(-5, 50), (-3, 53), (-5, 55), (-3, 57), (-4, 58), (-6, 57), (-8, 55),
     (-6, 53), (-5, 51)],
    # Asia (Russia + Central + East, one mass)
    [(30, 46), (32, 47), (38, 47), (45, 48), (50, 46), (55, 51), (60, 51),
     (68, 50), (75, 50), (85, 50), (95, 50), (105, 50), (110, 51),
     (118, 52), (125, 50), (130, 48), (135, 45), (138, 46), (140, 48),
     (141, 52), (137, 55), (140, 58), (150, 60), (158, 62), (165, 65),
     (172, 66), (178, 66), (178, 64), (170, 62), (160, 58), (155, 55),
     (150, 50), (145, 48), (142, 44), (140, 42), (140, 38), (138, 36),
     (135, 34), (132, 33), (129, 33), (126, 34), (122, 31), (121, 28),
     (120, 25), (118, 22), (114, 21), (110, 20), (108, 17), (106, 10),
     (104, 8), (103, 5), (101, 6), (100, 9), (99, 12), (98, 15),
     (96, 16), (94, 17), (92, 20), (91, 22), (89, 22), (86, 20),
     (84, 19), (80, 15), (79, 10), (77, 8), (76, 10), (73, 16),
     (72, 20), (70, 22), (67, 24), (64, 25), (61, 25), (57, 26),
     (52, 26), (50, 27), (48, 29), (48, 30), (50, 29), (54, 27),
     (56, 26), (58, 24), (59, 22), (57, 19), (55, 17), (52, 15),
     (49, 14), (45, 12), (43, 12), (44, 15), (46, 18), (48, 20),
     (50, 22), (52, 24), (54, 24), (56, 26), (57, 27), (57, 29),
     (54, 29), (51, 30), (49, 30), (47, 30), (48, 28), (50, 26),
     (51, 25), (54, 24), (55, 24), (56, 26), (58, 28), (60, 29),
     (61, 30), (63, 31), (66, 33), (70, 34), (72, 35), (74, 36),
     (76, 37), (78, 36), (80, 35), (82, 34), (84, 33), (86, 32),
     (88, 31), (90, 30), (92, 29), (95, 29), (97, 28), (99, 27),
     (101, 26), (103, 24), (105, 23), (107, 22), (108, 21), (106, 20),
     (104, 18), (102, 17), (100, 16), (98, 15), (95, 16), (93, 17),
     (90, 18), (88, 19), (85, 19), (82, 20), (80, 22), (78, 24),
     (76, 26), (74, 28), (72, 30), (70, 32), (68, 34), (66, 36),
     (64, 38), (62, 40), (60, 42), (58, 44), (56, 46), (52, 46),
     (48, 47), (44, 47), (40, 47), (36, 46), (33, 46)],
    # India peninsula patch (fills the triangle south of the Asia mass)
    [(72, 20), (73, 16), (76, 10), (77, 8), (79, 10), (80, 15),
     (84, 19), (86, 20), (80, 22), (76, 26), (72, 24)],
    # Indonesia / Papua blobs
    [(95, 5), (100, 0), (104, -3), (107, -6), (105, -6), (101, -2),
     (97, 2)],
    [(109, -1), (113, -2), (117, -3), (119, -1), (116, 1), (111, 1)],
    [(119, -1), (122, -3), (120, -5), (118, -3)],
    [(131, -1), (136, -2), (141, -3), (145, -5), (147, -7), (143, -8),
     (138, -7), (133, -4)],
    # Japan arc
    [(130, 31), (132, 33), (135, 34), (137, 35), (139, 36), (140, 38),
     (141, 40), (141, 43), (140, 44), (139, 41), (137, 38), (135, 36),
     (132, 34), (130, 32)],
    # Australia
    [(113, -22), (114, -28), (115, -33), (118, -35), (124, -33),
     (129, -32), (132, -32), (135, -35), (137, -35), (139, -37),
     (141, -38), (145, -38), (147, -38), (150, -37), (150, -33),
     (153, -30), (153, -26), (151, -22), (149, -19), (146, -18),
     (143, -15), (142, -11), (142, -14), (141, -17), (140, -18),
     (137, -16), (136, -15), (135, -12), (132, -11), (130, -12),
     (126, -14), (122, -17), (118, -20), (114, -21)],
    # New Zealand
    [(167, -46), (170, -44), (172, -42), (174, -40), (176, -38),
     (178, -37), (176, -37), (173, -39), (171, -41), (169, -43),
     (167, -45)],
]

# ---------------------------------------------------------------- scenes
# Every scene draws inside the rect (x, y, w, h); the caller sets the clip.
def _sky(x, y, w, h, col=SKY):
    fill_rect(x, y, w, h, col)


def _ground(x, y, w, h, gy, col):
    fill_rect(x, y + gy, w, h - gy, col)


def scene_buffett(x, y, w, h):
    # an obituary for a money man: the scene sits in a deep blue-green,
    # the darkest of the three hero skies, with the chart and the great
    # number picked out in cream against it
    _sky(x, y, w, h, (126, 170, 158))
    # a darker band across the top of the sky gives the scene depth,
    # and two low clouds drift behind the chart
    fill_rect(x, y, w, h * 0.30, (92, 140, 130))
    for (ccx, ccy, cr) in ((0.16, 0.16, 0.055), (0.24, 0.13, 0.042),
                           (0.70, 0.10, 0.048), (0.78, 0.13, 0.036)):
        fill_circle(x + w * ccx, y + h * ccy, w * cr, (198, 220, 206))
    fill_circle(x + w * 0.90, y + h * 0.14, h * 0.08, RUST)
    # long rising chart line across the upper sky, with a fainter
    # second line beneath it — the index he beat for sixty years
    pts2 = [(x + w * 0.03, y + h * 0.60), (x + w * 0.18, y + h * 0.565),
            (x + w * 0.30, y + h * 0.575), (x + w * 0.42, y + h * 0.50),
            (x + w * 0.52, y + h * 0.475), (x + w * 0.585, y + h * 0.40)]
    polyline(pts2, 1.8, (170, 205, 190))
    pts = [(x + w * 0.03, y + h * 0.52), (x + w * 0.18, y + h * 0.46),
           (x + w * 0.30, y + h * 0.48), (x + w * 0.42, y + h * 0.34),
           (x + w * 0.52, y + h * 0.30), (x + w * 0.60, y + h * 0.13)]
    polyline(pts, 3.0, PAPER)
    ax, ay = pts[-1]
    fill_poly([(ax, ay), (ax - 11, ay + 1.5), (ax - 3.5, ay + 8.5)], PAPER)
    draw_text(x + w * 0.098, y + h * 0.05, h * 0.30, "96", PAPER, "franklin_xb")
    # Omaha skyline along the bottom: uneven ink towers, punched windows
    base = y + h
    towers = [(0.00, 0.26, 0.09), (0.08, 0.36, 0.07), (0.155, 0.28, 0.10),
              (0.265, 0.42, 0.08), (0.355, 0.30, 0.06), (0.425, 0.38, 0.09)]
    for (fx, fh, fw) in towers:
        bx, bw = x + w * fx, w * fw
        bh = h * fh
        fill_rect(bx, base - bh, bw, bh, INK)
        for wy in range(int(base - bh) + 5, int(base) - 5, 10):
            for wx in range(int(bx) + 3, int(bx + bw) - 3, 7):
                if (wx * 7 + wy * 13) % 3:
                    fill_rect(wx, wy, 3.0, 4.2, PAPER)
    # the Oracle himself, at right: a bust with white hair, round
    # glasses, suit and tie — the face a century of savers watched.
    # The bust stands on a memorial plinth (drawn last, over the
    # suit's hem, with an inscribed plaque on its face).
    cx, cy, r = x + w * 0.76, y + h * 0.42, h * 0.205
    # shoulders / suit
    fill_poly([(cx - r * 1.60, base), (cx - r * 1.18, y + h * 0.68),
               (cx - r * 0.36, y + h * 0.615), (cx + r * 0.36, y + h * 0.615),
               (cx + r * 1.18, y + h * 0.68), (cx + r * 1.60, base)], INK)
    # lapel edges catch the light
    line(cx - r * 0.36, y + h * 0.625, cx - r * 0.06, y + h * 0.86, 1.6, GREY)
    line(cx + r * 0.36, y + h * 0.625, cx + r * 0.06, y + h * 0.86, 1.6, GREY)
    # shirt V and tie
    fill_poly([(cx - r * 0.35, y + h * 0.625), (cx + r * 0.35, y + h * 0.625),
               (cx, y + h * 0.88)], PAPER)
    fill_poly([(cx - r * 0.10, y + h * 0.64), (cx + r * 0.10, y + h * 0.64),
               (cx + r * 0.055, y + h * 0.80), (cx, y + h * 0.875),
               (cx - r * 0.055, y + h * 0.80)], RUST)
    # head, then a white-hair crescent across the top
    fill_circle(cx, cy, r, INK)
    fill_circle(cx, cy - r * 0.52, r * 0.94, PAPER)
    fill_circle(cx, cy + r * 0.14, r * 0.90, INK)
    # round glasses: light rings on the dark face, bridge and temples
    gy = cy + r * 0.10
    for gx in (cx - r * 0.40, cx + r * 0.40):
        fill_circle(gx, gy, r * 0.215, PAPER)
        fill_circle(gx, gy, r * 0.135, INK)
    line(cx - r * 0.185, gy, cx + r * 0.185, gy, 2.2, PAPER)
    line(cx - r * 0.615, gy, cx - r * 0.97, gy - r * 0.10, 2.2, PAPER)
    line(cx + r * 0.615, gy, cx + r * 0.97, gy - r * 0.10, 2.2, PAPER)
    # the plinth ledge across the bottom of the bust, plaque centred
    fill_poly([(cx - r * 1.74, base), (cx - r * 1.56, base - h * 0.118),
               (cx + r * 1.56, base - h * 0.118), (cx + r * 1.74, base)],
              (52, 56, 66))
    fill_rect(cx - r * 0.80, base - h * 0.092, r * 1.60, h * 0.054, PAPER)
    line(cx - r * 0.62, base - h * 0.065, cx + r * 0.62, base - h * 0.065,
         1.6, GREY)


def scene_summit(x, y, w, h):
    # diplomacy gets the warm light: a sand-gold sky and a tawny ridge,
    # against the first hero's deep blue-green
    _sky(x, y, w, h, (233, 205, 169))
    # pale sun, high left — this scene's own light
    fill_circle(x + w * 0.075, y + h * 0.115, h * 0.055, (222, 178, 102))
    # a distant ridge behind the hall, low and jagged, for depth
    fill_poly([(x, y + h * 0.235), (x + w * 0.10, y + h * 0.155),
               (x + w * 0.19, y + h * 0.205), (x + w * 0.30, y + h * 0.125),
               (x + w * 0.41, y + h * 0.19), (x + w * 0.52, y + h * 0.145),
               (x + w * 0.63, y + h * 0.21), (x + w * 0.74, y + h * 0.135),
               (x + w * 0.85, y + h * 0.195), (x + w * 0.93, y + h * 0.16),
               (x + w, y + h * 0.21), (x + w, y + h * 0.235)], (192, 152, 112))
    # hall silhouette behind
    fill_rect(x + w * 0.06, y + h * 0.30, w * 0.88, h * 0.10, INK)
    fill_poly([(x + w * 0.02, y + h * 0.30), (x + w * 0.98, y + h * 0.30),
               (x + w * 0.90, y + h * 0.20), (x + w * 0.10, y + h * 0.20)], INK)
    # state medallion on the pediment
    fill_circle(x + w * 0.50, y + h * 0.252, h * 0.036, PAPER)
    fill_circle(x + w * 0.50, y + h * 0.252, h * 0.020, RUST)
    for i in range(7):
        cx = x + w * (0.12 + i * 0.125)
        fill_rect(cx, y + h * 0.40, w * 0.035, h * 0.30, INK)
    fill_rect(x, y + h * 0.70, w, h * 0.30, (219, 192, 152))
    # flags (smaller, set back)
    for fx in (0.13, 0.84):
        px = x + w * fx
        line(px, y + h * 0.72, px, y + h * 0.13, 2.4, INK)
        fill_poly([(px, y + h * 0.13), (px + w * 0.095, y + h * 0.165),
                   (px + w * 0.095, y + h * 0.25), (px, y + h * 0.285)],
                  (196, 44, 36))
    px = x + w * 0.84
    fill_rect(px, y + h * 0.185, w * 0.095, h * 0.022, NAVY)
    # red carpet
    fill_poly([(x + w * 0.27, y + h), (x + w * 0.73, y + h),
               (x + w * 0.63, y + h * 0.72), (x + w * 0.37, y + h * 0.72)],
              (164, 56, 42))
    fh = h * 0.60
    # soft shadows pool under the two leaders
    for fx in (0.425, 0.575):
        fill_poly([(x + w * (fx - 0.085), y + h * 0.995),
                   (x + w * (fx + 0.085), y + h * 0.995),
                   (x + w * (fx + 0.055), y + h * 0.955),
                   (x + w * (fx - 0.055), y + h * 0.955)], (198, 172, 130))
    figure(x + w * 0.425, y + h * 0.985, fh, INK, "shake_r")
    figure(x + w * 0.575, y + h * 0.985, fh, INK, "shake_l")
    # the tea table between them — this was a tea chat, not just a photo
    tx, ty2 = x + w * 0.50, y + h * 0.795
    fill_rect(tx - w * 0.075, ty2, w * 0.15, h * 0.022, INK)
    # a cloth draped over the table's front edge
    fill_poly([(tx - w * 0.068, ty2 + h * 0.022), (tx + w * 0.068, ty2 + h * 0.022),
               (tx + w * 0.060, ty2 + h * 0.105), (tx - w * 0.060, ty2 + h * 0.105)],
              WHITE)
    line(tx - w * 0.068, ty2 + h * 0.10, tx + w * 0.068, ty2 + h * 0.10, 1.2, GREY)
    fill_rect(tx - w * 0.058, ty2 + h * 0.022, w * 0.014, h * 0.155, INK)
    fill_rect(tx + w * 0.044, ty2 + h * 0.022, w * 0.014, h * 0.155, INK)
    # teapot: white body, lid knob, spout and handle
    fill_circle(tx, ty2 - h * 0.045, h * 0.052, WHITE)
    fill_circle(tx, ty2 - h * 0.105, h * 0.016, WHITE)
    fill_poly([(tx - w * 0.028, ty2 - h * 0.055), (tx - w * 0.052, ty2 - h * 0.085),
               (tx - w * 0.048, ty2 - h * 0.028)], WHITE)
    line(tx + w * 0.026, ty2 - h * 0.075, tx + w * 0.048, ty2 - h * 0.045, 2.6, WHITE)
    # two cups, each with a double curl of steam
    for cxx in (tx - w * 0.052, tx + w * 0.040):
        fill_poly([(cxx, ty2 - h * 0.030), (cxx + w * 0.026, ty2 - h * 0.030),
                   (cxx + w * 0.021, ty2), (cxx + w * 0.005, ty2)], WHITE)
        line(cxx + w * 0.008, ty2 - h * 0.048, cxx + w * 0.005, ty2 - h * 0.082,
             1.3, GREY)
        line(cxx + w * 0.018, ty2 - h * 0.048, cxx + w * 0.021, ty2 - h * 0.088,
             1.3, GREY)


def dome(cx, base_y, r, col):
    import math
    pts = []
    for i in range(13):
        a = math.pi * i / 12
        pts.append((cx - r * math.cos(a), base_y - r * math.sin(a)))
    pts.append((cx + r, base_y))
    pts.append((cx - r, base_y))
    fill_poly(pts, col)


def scene_india(x, y, w, h):
    # a warm ivory sky, saffron-tinted, for the house and its flag
    _sky(x, y, w, h, (240, 222, 182))
    base = y + h * 0.94
    _ground(x, y, w, h, h * 0.94, (208, 192, 152))
    # parliament: platform, colonnade, dome
    fill_rect(x + w * 0.04, base - h * 0.06, w * 0.60, h * 0.06, INK)
    for i in range(8):
        cx = x + w * (0.075 + i * 0.070)
        fill_rect(cx, base - h * 0.42, w * 0.024, h * 0.36, INK)
    fill_rect(x + w * 0.04, base - h * 0.48, w * 0.60, h * 0.065, INK)
    dome(x + w * 0.34, base - h * 0.475, w * 0.088, INK)
    fill_rect(x + w * 0.325, base - h * 0.635, w * 0.03, h * 0.045, INK)
    # the flag over the dome: three small bands on the finial
    fill_rect(x + w * 0.34 - 0.8, base - h * 0.685, 1.6, h * 0.045, INK)
    fill_rect(x + w * 0.34, base - h * 0.685, w * 0.030, h * 0.014, (214, 128, 44))
    fill_rect(x + w * 0.34, base - h * 0.671, w * 0.030, h * 0.014, WHITE)
    fill_rect(x + w * 0.34, base - h * 0.657, w * 0.030, h * 0.014, (44, 116, 74))
    # trees flanking the house — trunk and an uneven two-lobed canopy
    for tx2 in (x + w * 0.055, x + w * 0.665):
        fill_rect(tx2 - 1.6, base - h * 0.20, 3.2, h * 0.20, INK)
        fill_circle(tx2 - w * 0.016, base - h * 0.235, w * 0.026, (86, 108, 66))
        fill_circle(tx2 + w * 0.014, base - h * 0.265, w * 0.031, (96, 118, 72))
    # the voters themselves, queued along the front — this bill is
    # about who gets to sit in the house behind them
    for i, fx in enumerate((0.10, 0.185, 0.27, 0.355, 0.44, 0.525)):
        fh2 = h * (0.30 + (i % 3) * 0.022)
        figure(x + w * fx, base + h * 0.055, fh2, INK, "stand")
    # one voter holds a ballot slip high
    bx2 = x + w * 0.615
    figure(bx2, base + h * 0.055, h * 0.315, INK, "stand")
    line(bx2 + h * 0.028, base + h * 0.055 - h * 0.315 * 0.72,
         bx2 + h * 0.075, base + h * 0.055 - h * 0.315 * 1.02, 3.4, INK)
    fill_rect(bx2 + h * 0.062, base + h * 0.055 - h * 0.315 * 1.13,
              h * 0.055, h * 0.075, WHITE)
    # 33% badge, top-left clear of the dome and of the number badge
    fill_circle(x + w * 0.165, y + h * 0.17, 16.5, RUST)
    draw_text(x + w * 0.165, y + h * 0.17 - 6.2, 11, "33%", WHITE, "franklin_b", align="c")
    draw_text(x + w * 0.165, y + h * 0.17 + 19, 6.4, TEXT["for_women"], INK, "arimo_b", align="c")
    # the new house size, big in the scene itself; seat bars below it
    draw_text(x + w * 0.845, y + h * 0.045, h * 0.21, "850", TEAL_DK,
              "franklin_xb", align="c")
    draw_text(x + w * 0.845, y + h * 0.285, 7.5, TEXT["seats"], INK,
              "franklin_b", align="c")
    bx = x + w * 0.735
    bw = w * 0.082
    draw_text(bx + bw / 2, y + h * 0.475, 8.5, "790", INK, "arimo_b", align="c")
    draw_text(bx + bw + 7 + bw / 2, y + h * 0.435, 8.5, "850", TEAL_DK,
              "arimo_b", align="c")
    fill_rect(bx, y + h * 0.58, bw, h * 0.36, GREY)
    fill_rect(bx + bw + 7, y + h * 0.54, bw, h * 0.40, TEAL_DK)


def scene_govt(x, y, w, h):
    _sky(x, y, w, h, (186, 200, 214))
    base = y + h * 0.96
    fill_rect(x + w * 0.08, base - h * 0.52, w * 0.56, h * 0.07, INK)
    for i in range(5):
        cx = x + w * (0.12 + i * 0.115)
        fill_rect(cx, base - h * 0.45, w * 0.03, h * 0.38, INK)
    fill_rect(x + w * 0.08, base - h * 0.07, w * 0.56, h * 0.07, INK)
    line(x + w * 0.36, base - h * 0.52, x + w * 0.36, base - h * 0.78, 2.4, INK)
    fill_poly([(x + w * 0.36, base - h * 0.78), (x + w * 0.50, base - h * 0.745),
               (x + w * 0.50, base - h * 0.66), (x + w * 0.36, base - h * 0.635)],
              (52, 84, 164))
    _ground(x, y, w, h, h * 0.96, (198, 190, 164))
    # ballot box with slip, front right
    bx, by = x + w * 0.70, base - h * 0.34
    fill_rect(bx, by, w * 0.22, h * 0.34, TEAL_DK)
    fill_rect(bx + w * 0.03, by + h * 0.05, w * 0.16, h * 0.035, INK)
    fill_poly([(bx + w * 0.075, by - h * 0.13), (bx + w * 0.135, by - h * 0.10),
               (bx + w * 0.125, by + h * 0.03), (bx + w * 0.065, by)], WHITE)
    figure(x + w * 0.665, base, h * 0.62, INK, "hold")


def scene_hormuz(x, y, w, h):
    # dusk over the strait: amber haze above a deep teal sea
    _sky(x, y, w, h, (226, 198, 148))
    # headlands closing in from both top corners
    fill_poly([(x, y), (x + w * 0.30, y), (x + w * 0.16, y + h * 0.34),
               (x, y + h * 0.40)], (158, 126, 84))
    fill_poly([(x + w, y), (x + w * 0.72, y), (x + w * 0.86, y + h * 0.30),
               (x + w, y + h * 0.44)], (158, 126, 84))
    # sea
    fill_rect(x, y + h * 0.40, w, h * 0.60, (58, 124, 120))
    for i in range(3):
        yy = y + h * (0.52 + i * 0.15)
        line(x + w * 0.06, yy, x + w * 0.30, yy, 1.6, (196, 224, 208))
        line(x + w * 0.68, yy + 4, x + w * 0.94, yy + 4, 1.6, (196, 224, 208))
    # tanker: hull, stern castle, containers, posts
    hy = y + h * 0.66
    fill_poly([(x + w * 0.16, hy), (x + w * 0.86, hy), (x + w * 0.79, hy + h * 0.15),
               (x + w * 0.24, hy + h * 0.15)], INK)
    fill_rect(x + w * 0.70, hy - h * 0.13, w * 0.10, h * 0.13, INK)
    fill_rect(x + w * 0.725, hy - h * 0.185, w * 0.05, h * 0.055, INK)
    cols = [TEAL_DK, RUST, NAVY, TEAL_DK]
    for i, c in enumerate(cols):
        fill_rect(x + w * (0.24 + i * 0.105), hy - h * 0.085, w * 0.09, h * 0.085, c)
    line(x + w * 0.20, hy, x + w * 0.20, hy - h * 0.16, 2.2, INK)
    # price line over the strait
    pts = [(x + w * 0.30, y + h * 0.30), (x + w * 0.45, y + h * 0.26),
           (x + w * 0.58, y + h * 0.28), (x + w * 0.74, y + h * 0.16)]
    polyline(pts, 2.6, RUST)
    tx, ty = x + w * 0.565, y + h * 0.065
    fill_rect(tx, ty, 52, 15, NAVY)
    draw_text(tx + 26, ty + 3.4, 8.6, "$95.80", WHITE, "arimo_b", align="c")


def scene_nepal(x, y, w, h):
    # a disaster scene in cold colours: steel-blue sky and ridges
    _sky(x, y, w, h, (166, 184, 198))
    far = (78, 96, 116)
    # far range (jagged, asymmetric)
    fill_poly([(x, y + h * 0.62), (x + w * 0.14, y + h * 0.30),
               (x + w * 0.22, y + h * 0.44), (x + w * 0.34, y + h * 0.18),
               (x + w * 0.44, y + h * 0.40), (x + w * 0.55, y + h * 0.26),
               (x + w * 0.68, y + h * 0.46), (x + w * 0.80, y + h * 0.24),
               (x + w * 0.90, y + h * 0.42), (x + w, y + h * 0.34),
               (x + w, y + h * 0.62)], far)
    # snow caps (irregular)
    for (px, py, s) in ((0.34, 0.18, 1.0), (0.80, 0.24, 0.8), (0.14, 0.30, 0.7)):
        cx, cy = x + w * px, y + h * py
        fill_poly([(cx - 13 * s, cy + 12 * s), (cx, cy), (cx + 4 * s, cy + 6 * s),
                   (cx + 9 * s, cy + 3 * s), (cx + 15 * s, cy + 13 * s),
                   (cx + 5 * s, cy + 10 * s), (cx - 3 * s, cy + 14 * s)], WHITE)
    # the declared toll, big in the sky above the range (right of the
    # story-number badge, which the card frame draws over the scene)
    draw_text(x + w * 0.125, y + h * 0.04, 12.5, "3,915", NAVY, "franklin_xb")
    # near ridge
    fill_poly([(x, y + h * 0.78), (x + w * 0.20, y + h * 0.52),
               (x + w * 0.33, y + h * 0.66), (x + w * 0.52, y + h * 0.46),
               (x + w * 0.63, y + h * 0.62), (x + w * 0.78, y + h * 0.55),
               (x + w, y + h * 0.70), (x + w, y + h * 0.80), (x, y + h * 0.82)], INK)
    # river band + village
    fill_rect(x, y + h * 0.82, w, h * 0.18, (138, 166, 182))
    polyline([(x + w * 0.05, y + h * 0.90), (x + w * 0.30, y + h * 0.87),
              (x + w * 0.55, y + h * 0.91), (x + w * 0.80, y + h * 0.88),
              (x + w * 0.97, y + h * 0.90)], 1.8, NAVY)
    for (hx, hs) in ((0.16, 1.0), (0.26, 0.7), (0.70, 0.85)):
        bx, by = x + w * hx, y + h * 0.82
        fill_rect(bx, by - 9 * hs, 11 * hs, 9 * hs, INK)
        fill_poly([(bx - 2 * hs, by - 9 * hs), (bx + 13 * hs, by - 9 * hs),
                   (bx + 5.5 * hs, by - 15 * hs)], RUST)


def scene_storm(x, y, w, h):
    _sky(x, y, w, h, (86, 100, 114))
    # cloud masses (overlapping circles, irregular)
    for (cx, cy, r) in ((0.16, 0.16, 0.16), (0.38, 0.11, 0.20), (0.62, 0.15, 0.17),
                        (0.84, 0.12, 0.19), (0.50, 0.22, 0.15)):
        fill_circle(x + w * cx, y + h * cy, w * r * 0.55, (62, 74, 86))
    # rain streaks
    for i in range(26):
        rx = x + w * ((i * 37 % 100) / 100.0)
        ry = y + h * (0.30 + (i * 53 % 40) / 100.0)
        line(rx, ry, rx - 5, ry + 12, 1.5, (52, 88, 94))
    # house left
    fill_rect(x + w * 0.05, y + h * 0.55, w * 0.20, h * 0.27, INK)
    fill_poly([(x + w * 0.03, y + h * 0.55), (x + w * 0.27, y + h * 0.55),
               (x + w * 0.15, y + h * 0.42)], INK)
    fill_rect(x + w * 0.12, y + h * 0.64, w * 0.05, h * 0.09, PAPER)
    # palms bent by wind
    for (px, bend) in ((0.52, 1.0), (0.74, 0.8), (0.90, 1.1)):
        bx, by = x + w * px, y + h * 0.84
        top = (bx + 14 * bend, by - h * 0.42)
        polyline([(bx, by), (bx + 5 * bend, by - h * 0.22), top], 3.4, INK)
        for a in range(5):
            ex = top[0] + (10 + a * 6) * bend
            ey = top[1] + (a - 1.6) * 4.5
            line(top[0], top[1], ex, ey, 2.0, INK)
    # flood band
    fill_rect(x, y + h * 0.84, w, h * 0.16, TEAL_LT)
    for i in range(4):
        yy = y + h * (0.875 + i * 0.032)
        line(x + w * (0.04 + i * 0.07), yy, x + w * (0.30 + i * 0.05), yy, 1.5, WHITE)
        line(x + w * (0.55 + i * 0.04), yy, x + w * (0.85 + i * 0.03), yy, 1.5, WHITE)


def scene_ai(x, y, w, h):
    # the machine scene goes dark: a deep indigo night with the gear,
    # the arm and the stars picked out in pale steel and gold
    _sky(x, y, w, h, (54, 56, 98))
    import math
    # gear (polygon with alternating radii, kept round)
    cx, cy, r1, r2 = x + w * 0.24, y + h * 0.44, w * 0.10, w * 0.074
    pts = []
    for i in range(24):
        r = r1 if i % 2 == 0 else r2
        a = i * math.pi / 12
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    fill_poly(pts, (198, 202, 224))
    fill_circle(cx, cy, w * 0.034, (54, 56, 98))
    # the prize the giants are chasing, big under the arm
    draw_text(x + w * 0.52, y + h * 0.68, 10.5, "€150bn", (240, 230, 196),
              "franklin_xb", align="c")
    # robot arm reaching from right base
    bx, by = x + w * 0.86, y + h * 0.96
    fill_rect(bx - w * 0.07, by - h * 0.10, w * 0.14, h * 0.10, (198, 202, 224))
    j1 = (bx - w * 0.02, by - h * 0.52)
    j2 = (x + w * 0.52, y + h * 0.30)
    line(bx, by - h * 0.08, j1[0], j1[1], 6.5, (198, 202, 224))
    line(j1[0], j1[1], j2[0], j2[1], 5.5, (198, 202, 224))
    fill_circle(j1[0], j1[1], 6, RUST)
    line(j2[0], j2[1], j2[0] - 8, j2[1] + 12, 3.4, (198, 202, 224))
    line(j2[0], j2[1], j2[0] + 7, j2[1] + 13, 3.4, (198, 202, 224))
    fill_circle(x + w * 0.475, y + h * 0.36, 5.5, RUST)
    # arc of stars across the top
    for i in range(7):
        sx = x + w * (0.40 + i * 0.088)
        sy = y + h * (0.13 - 0.045 * abs(i - 3) / 3.0)
        s = 4.6
        fill_poly([(sx, sy - s), (sx + s * 0.32, sy - s * 0.32), (sx + s, sy),
                   (sx + s * 0.32, sy + s * 0.32), (sx, sy + s),
                   (sx - s * 0.32, sy + s * 0.32), (sx - s, sy),
                   (sx - s * 0.32, sy - s * 0.32)], (240, 230, 196))
    _ground(x, y, w, h, h * 0.96, (86, 72, 110))


def scene_cricket(x, y, w, h):
    _sky(x, y, w, h, (206, 220, 178))
    _ground(x, y, w, h, h * 0.70, (116, 146, 88))
    line(x, y + h * 0.70, x + w, y + h * 0.70, 2, (96, 126, 70))
    # stumps behind
    for i in range(3):
        sx = x + w * 0.13 + i * 7
        fill_rect(sx, y + h * 0.44, 3.6, h * 0.28, (216, 186, 110))
    fill_rect(x + w * 0.13, y + h * 0.425, 17, 2.6, (216, 186, 110))
    # batsman mid-swing
    bx, by = x + w * 0.40, y + h * 0.97
    fh = h * 0.60
    figure(bx, by, fh, INK, "stand")
    # arms + bat raised to the right (drawn over the figure)
    sh = (bx + fh * 0.05, by - fh * 0.80)
    hands = (bx + fh * 0.30, by - fh * 0.98)
    line(sh[0], sh[1], hands[0], hands[1], 5.2, INK)
    tip = (hands[0] + fh * 0.30, hands[1] - fh * 0.30)
    line(hands[0], hands[1], tip[0], tip[1], 6.5, (150, 118, 74))
    # ball with seam, flying right
    cx, cy, r = x + w * 0.80, y + h * 0.30, h * 0.115
    fill_circle(cx, cy, r, (178, 44, 34))
    for t in (-0.45, 0.45):
        sx = cx + r * t
        line(sx, cy - r * 0.72, sx + r * 0.16, cy, 1.6, WHITE)
        line(sx + r * 0.16, cy, sx, cy + r * 0.72, 1.6, WHITE)
    draw_text(x + w * 0.70, y + h * 0.52, h * 0.20, "105", TEAL_DK, "franklin_xb")


def scene_senate(x, y, w, h):
    _sky(x, y, w, h, (228, 198, 176))
    base = y + h * 0.80
    fill_rect(x + w * 0.10, base - h * 0.06, w * 0.52, h * 0.06, INK)
    for i in range(6):
        cx = x + w * (0.14 + i * 0.082)
        fill_rect(cx, base - h * 0.30, w * 0.024, h * 0.24, INK)
    fill_rect(x + w * 0.10, base - h * 0.35, w * 0.52, h * 0.055, INK)
    dome(x + w * 0.36, base - h * 0.345, w * 0.105, INK)
    fill_rect(x + w * 0.35, base - h * 0.50, w * 0.02, h * 0.045, INK)
    # file boxes in front
    _ground(x, y, w, h, h * 0.80, (206, 182, 152))
    boxes = [(0.60, 0.66, 0.30, 0.15), (0.63, 0.50, 0.26, 0.15), (0.585, 0.815, 0.33, 0.135)]
    for (fx, fy, fw, fh) in boxes:
        fill_rect(x + w * fx, y + h * fy, w * fw, h * fh, PAPER_DK)
        line(x + w * fx, y + h * fy, x + w * (fx + fw), y + h * fy, 1.6, INK)
        line(x + w * (fx + 0.03), y + h * (fy + fh * 0.45), x + w * (fx + fw * 0.6),
             y + h * (fy + fh * 0.45), 1.6, GREY)


def scene_strikes(x, y, w, h):
    _sky(x, y, w, h, (126, 132, 140))
    # the day's death toll, large against the grey sky (right of the
    # story-number badge, which the card frame draws over the scene)
    draw_text(x + w * 0.135, y + h * 0.045, 15, "24", WHITE, "franklin_xb")
    base = y + h
    towers = [(0.00, 0.44, 0.12), (0.13, 0.60, 0.10), (0.24, 0.48, 0.13),
              (0.38, 0.66, 0.09), (0.48, 0.52, 0.12), (0.61, 0.70, 0.10),
              (0.72, 0.50, 0.13), (0.86, 0.58, 0.14)]
    for (fx, fh, fw) in towers:
        fill_rect(x + w * fx, base - h * fh, w * fw, h * fh, (44, 48, 50))
    # glow at one base
    fill_circle(x + w * 0.655, base - h * 0.06, h * 0.075, RUST)
    # two smoke columns: stacked, drifting circles
    for (sx, drift, n) in ((0.30, 1.0, 6), (0.66, -0.7, 7)):
        for i in range(n):
            cx = x + w * sx + drift * i * i * 0.9
            cy = base - h * 0.55 - i * h * 0.062
            r = h * (0.055 + i * 0.016)
            fill_circle(cx, cy, r, (66, 68, 74))


def scene_ebola(x, y, w, h):
    _sky(x, y, w, h, (188, 220, 208))
    _ground(x, y, w, h, h * 0.94, (198, 190, 164))
    # health worker holding a vial up, drawn large enough to read
    fh = h * 0.84
    figure(x + w * 0.30, y + h * 0.97, fh, INK, "hold")
    head_cy = y + h * 0.97 - fh + fh * 0.085
    fill_rect(x + w * 0.30 - fh * 0.15, head_cy - fh * 0.105,
              fh * 0.30, fh * 0.08, TEAL_DK)  # cap band on the head
    # big vial at right
    vx, vy, vw, vh = x + w * 0.58, y + h * 0.22, w * 0.20, h * 0.62
    fill_rect(vx, vy, vw, vh, WHITE)
    line(vx, vy, vx, vy + vh, 2.2, INK)
    line(vx + vw, vy, vx + vw, vy + vh, 2.2, INK)
    line(vx, vy + vh, vx + vw, vy + vh, 2.2, INK)
    fill_rect(vx, vy + vh * 0.45, vw, vh * 0.55, TEAL_LT)
    fill_rect(vx + vw * 0.18, vy - h * 0.07, vw * 0.64, h * 0.07, INK)
    # cross badge
    fill_circle(x + w * 0.845, y + h * 0.20, 13, WHITE)
    fill_rect(x + w * 0.845 - 2.2, y + h * 0.20 - 7.5, 4.4, 15, RUST)
    fill_rect(x + w * 0.845 - 7.5, y + h * 0.20 - 2.2, 15, 4.4, RUST)
    # the word TRIAL as a label on the vial itself
    draw_text(x + w * 0.68, y + h * 0.545, 8.5, TEXT["trial"], INK, "franklin_b", align="c")


def scene_haiti(x, y, w, h):
    _sky(x, y, w, h, (242, 216, 164))
    fill_circle(x + w * 0.87, y + h * 0.17, h * 0.085, RUST)
    base = y + h * 0.88
    # hospital block
    fill_rect(x + w * 0.16, base - h * 0.58, w * 0.52, h * 0.58, WHITE)
    fill_rect(x + w * 0.16, base - h * 0.58, w * 0.52, h * 0.07, TEAL_DK)
    for r in range(2):
        for c in range(4):
            fill_rect(x + w * (0.21 + c * 0.115), base - h * (0.44 - r * 0.17),
                      w * 0.07, h * 0.10, TEAL_LT)
    fill_rect(x + w * 0.375, base - h * 0.20, w * 0.09, h * 0.20, INK)
    # cross on the facade
    cx, cy = x + w * 0.42, base - h * 0.335
    fill_rect(cx - 2.4, cy - 8, 4.8, 16, RUST)
    fill_rect(cx - 8, cy - 2.4, 16, 4.8, RUST)
    # awning + queue of figures
    fill_poly([(x + w * 0.30, base - h * 0.20), (x + w * 0.56, base - h * 0.20),
               (x + w * 0.60, base - h * 0.13), (x + w * 0.27, base - h * 0.13)], TEAL)
    _ground(x, y, w, h, h * 0.88, (212, 192, 150))
    for i, fx in enumerate((0.70, 0.78, 0.86)):
        figure(x + w * fx, y + h * 0.99, h * (0.34 - i * 0.02), INK, "stand")


SCENE_FN = {"govt": scene_govt, "hormuz": scene_hormuz, "nepal": scene_nepal,
            "storm": scene_storm, "ai": scene_ai, "cricket": scene_cricket,
            "senate": scene_senate, "strikes": scene_strikes,
            "ebola": scene_ebola, "haiti": scene_haiti}
HERO_SCENE = {1: scene_buffett, 2: scene_summit, 3: scene_india}


# story number -> (lon, lat) for map pins
PINS = {
    1: (-96, 41), 2: (116, 40), 3: (77, 29), 4: (35, 32), 5: (56, 26),
    6: (85, 28), 7: (-118, 34), 8: (2, 49), 9: (149, -35), 10: (-77, 39),
    11: (30, 50), 12: (23, -3), 13: (-72, 18), 14: (-74, 40), 15: (-118, 34),
    16: (-76, 45), 17: (-122, 37), 18: (-102, 23), 19: (-58, -25),
    20: (-48, -16), 21: (2, 49), 22: (2, 47), 23: (2, 44), 24: (12, 43),
    25: (48, 46), 26: (30, 50), 27: (75, 8), 28: (-17, 15), 29: (30, 15),
    30: (32, 1), 31: (-77, 39), 32: (51, 42), 33: (31, 35), 34: (73, 19),
    35: (73, 19), 36: (67, 25), 37: (90, 24), 38: (79, 21), 39: (78, 21),
    40: (140, 36), 41: (122, 30), 42: (100, 14), 43: (102, 3),
    44: (107, -6), 45: (149, -35),
}


def pin_positions(mw=308, mh=132):
    """Deterministic de-overlap of the story-locator pins.

    Several stories share a city (Los Angeles, Mumbai, Canberra,
    Paris, Kyiv), so raw pins stack exactly. Each pin keeps its true
    point as an anchor dot; if another pin is already within 12.4 px,
    the pin is nudged along a fixed ring of candidate offsets (same
    order every run — no randomness) and tied back with a hairline
    leader. The locator keeps all 40 stories: the briefs carry no
    other geographic anchor, so dropping to the 13 headline stories
    would leave most of the page unfindable on the map. Returns
    {orig_num: (x, y, true_x, true_y)} in map-relative coordinates,
    for every story that is printed."""
    kept = [b for b in BRIEFS if b[0] not in DROP_BRIEFS]
    disp = {}
    nxt = 14
    for b in kept:
        disp[b[0]] = nxt
        nxt += 1
    order = [(st[0], st[0]) for st in HEROES] + \
            [(st[0], st[0]) for st in CARDS] + \
            [(b[0], disp[b[0]]) for b in kept]
    order.sort(key=lambda t: t[1])
    import math
    cands = [(0.0, 0.0)]
    for r in (7.5, 12.5, 18.0, 24.0, 30.0):
        steps = 8 if r < 24.0 else 16
        for k in range(steps):
            a = math.pi * (2.0 * k / steps - 0.5)
            cands.append((r * math.cos(a), r * math.sin(a)))
    placed = []
    out = {}
    for orig, _dn in order:
        lo, la = PINS[orig]
        tx = (lo + 168) / 360 * mw
        tyv = (84 - la) / 142 * mh
        best, best_d = None, -1.0
        for (ox, oy) in cands:
            px, py = tx + ox, tyv + oy
            if not (6.2 <= px <= mw - 6.2 and 6.2 <= py <= mh - 6.2):
                continue
            d = min(((px - qx) ** 2 + (py - qy) ** 2) ** 0.5
                    for (qx, qy) in placed) if placed else 99.0
            if d >= 12.4:
                best, best_d = (px, py), d
                break
            if d > best_d:
                best, best_d = (px, py), d
        if best is None:
            best = (tx, tyv)
        placed.append(best)
        out[orig] = (best[0], best[1], tx, tyv)
    return out


# ---------------------------------------------------------------- layout
def hline(x, y, w, wdt, col=INK):
    fill_rect(x, y, w, wdt, col)


def star(cx, cy, r, col):
    import math
    pts = []
    for i in range(16):
        rr = r if i % 2 == 0 else r * 0.38
        a = i * math.pi / 8 - math.pi / 2
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    fill_poly(pts, col)


def badge(x, y, num, col=TEAL_DK, big=False):
    s = 19 if big else 15
    fill_rect(x, y, s, s, col)
    draw_text(x + s / 2, y + (3.2 if big else 2.6), 10.5 if big else 8.6,
              str(num), WHITE, "franklin_b", align="c")


def build():
    RCOL = region_color_map()

    # ---- frame: a single ink border + one teal hairline, nothing more
    fill_rect(0, 0, PW, PW, PAPER)
    hline(8, 8, PW - 16, 3, INK)
    hline(8, PW - 11, PW - 16, 3, INK)
    fill_rect(8, 8, 3, PW - 16, INK)
    fill_rect(PW - 11, 8, 3, PW - 16, INK)
    hline(14.5, 14.5, PW - 29, 1.0, TEAL_DK)
    hline(14.5, PW - 15.5, PW - 29, 1.0, TEAL_DK)
    fill_rect(14.5, 14.5, 1.0, PW - 29, TEAL_DK)
    fill_rect(PW - 15.5, 14.5, 1.0, PW - 29, TEAL_DK)

    # ---- masthead: the nameplate steps back; the DATE is the largest
    # type on the page, as in every classic front page
    npw = text_width(TEXT["nameplate"], "playfair_b", 18, 0.8)
    star(PW / 2 - npw / 2 - 20, 30, 6, TEAL_DK)
    star(PW / 2 + npw / 2 + 20, 30, 6, TEAL_DK)
    draw_text(PW / 2, 21, 18, TEXT["nameplate"], INK, "playfair_b", 0.8, "c")
    draw_text(26, 25, 7.2, TEXT["folio_l"], INK, "arimo_b", 0.3)
    draw_text(PW - 26, 25, 7.2, TEXT["folio_r"], INK, "arimo_b", 0.3, "r")
    hline(26, 44, PW - 52, 1.2, INK)
    dsize = fit_size(TEXT["date"], "lora_b", 35, PW - 80, 0.4)
    draw_text(PW / 2, 51, dsize, TEXT["date"], INK, "lora_b", 0.4, "c")
    hline(26, 93, PW - 52, 3.2, INK)
    hline(26, 98.5, PW - 52, 1.0, INK)

    # ---- stats strip
    sy = 106
    cw = (PW - 52) / 6
    for i, (num, cap) in enumerate(STATS):
        cx = 26 + i * cw
        if i:
            fill_rect(cx, sy + 4, 0.9, 42, GREY)
        size = fit_size(num, "franklin_xb", 19, cw - 14)
        draw_text(cx + cw / 2, sy + 2, size, num, TEAL_DK, "franklin_xb", align="c")
        draw_text(cx + cw / 2, sy + 30, 6.1, cap, GREY, "arimo_b", 0.2, "c")
    hline(26, sy + 50, PW - 52, 1.0, INK)

    # ---- region bar: a total segment, then one segment per region in
    # the region's colour — the counts sum to the total, on the page,
    # so the accounting can be checked at a glance
    ry = 162
    segs = [(TEXT["stories_total"], INK)] + \
           [(f"{name} {n}", RCOL[name]) for (name, n) in REGIONS]
    rsize = 7.8
    while True:
        widths = [text_width(t, "arimo_b", rsize, 0.3) + 13 for (t, _c) in segs]
        if sum(widths) <= PW - 52 or rsize <= 5.8:
            break
        rsize -= 0.2
    rx = 26 + max(0.0, (PW - 52 - sum(widths)) / 2)
    for (label, colr), wseg in zip(segs, widths):
        fill_rect(rx, ry, wseg, 21, colr)
        draw_text(rx + wseg / 2, ry + 6.6, rsize, label, WHITE, "arimo_b", 0.3, "c")
        rx += wseg

    # ---- timeline
    ty = 190
    draw_text(26, ty + 1, 8.4, TEXT["timeline_l1"], TEAL_DK, "franklin_b")
    draw_text(26, ty + 11, 8.4, TEXT["timeline_l2"], TEAL_DK, "franklin_b")
    tx0, tx1 = 108, PW - 26
    hline(tx0, ty + 11, tx1 - tx0, 1.1, TEAL)
    for i, (city, desc) in enumerate(TIMELINE):
        cx = tx0 + (tx1 - tx0) * (i + 0.5) / len(TIMELINE)
        fill_circle(cx, ty + 11, 2.4, TEAL_DK)
        draw_text(cx, ty - 2.5, 7.6, city, INK, "franklin_b", 0.2, align="c")
        if desc:
            dsz = fit_size(desc, "arimo_r", 5.3, (tx1 - tx0) / len(TIMELINE) - 6,
                           floor=4.4)
            draw_text(cx, ty + 15.0, dsz, desc, INK, "arimo_r", align="c")
    hline(26, ty + 31.5, PW - 52, 1.0, INK)

    # ---- heroes. MEASURED LAYOUT: every text block is wrapped and
    # measured before anything is drawn; the row height is the tallest
    # measured block, so no label can ever slide under the next band.
    hy = 226
    hw = (PW - 52 - 2 * 24) / 3
    h_scene = 106
    h_font, h_cap, h_lh = "playfair_b", 14.5, 17.9   # serif display face
    hero_meas = []
    for st in HEROES:
        hl = wrap_text(st[4], h_font, h_cap, hw - 2)
        sl = wrap_text(st[5], "arimo_r", 7.9, hw - 2)[:4]
        wl = wrap_text(st[6], "arimo_r", 7.3, hw - 2)
        hero_meas.append((hl, sl, wl))

    def hero_h_of(m):
        hl, sl, wl = m
        return (h_scene + 6 + 11 + len(hl) * h_lh + 4 + len(sl) * 10.35
                + 4 + 9 + 2 + len(wl) * 9.55 + 3 + 11)

    hero_h = max(hero_h_of(m) for m in hero_meas)
    for i, st in enumerate(HEROES):
        num, reg, place, cat, head, summ, why, src, cert = st
        hl, sl, wl = hero_meas[i]
        x = 26 + i * (hw + 24)
        set_clip(x, hy, hw, h_scene)
        HERO_SCENE[num](x, hy, hw, h_scene)
        full_clip()
        fill_rect(x, hy, hw, 1.2, INK)
        fill_rect(x, hy + h_scene - 1.2, hw, 1.2, INK)
        fill_rect(x, hy, 1.2, h_scene, INK)
        fill_rect(x + hw - 1.2, hy, 1.2, h_scene, INK)
        badge(x + 5, hy + 5, num, RCOL[reg], big=True)
        yy = hy + h_scene + 6
        draw_text(x, yy, 6.6, f"{place} — {cat}", RCOL[reg], "arimo_b", 0.3)
        yy += 11
        for ln in hl:
            draw_text(x, yy, h_cap, ln, INK, h_font)
            yy += h_lh
        yy += 4
        for ln in sl:
            draw_text(x, yy, 7.9, ln, INK, "arimo_r")
            yy += 10.35
        yy += 4
        draw_text(x, yy, 6.3, TEXT["why"], RUST, "arimo_b", 0.4)
        yy += 9
        for ln in wl:
            draw_text(x, yy + 2, 7.3, ln, INK, "arimo_r")
            yy += 9.55
        yy += 3
        draw_text(x, yy + 1.5, 6.3, TEXT["sources"] + src.upper(),
                  GREY, "arimo_b", 0.3)
        chip(x + hw - (text_width(cert, "arimo_b", 6.2, 0.4) + 7),
             yy, cert, CHIP_COL[cert])
        if i < 2:
            fill_rect(x + hw + 11.5, hy + 2, 0.9, hero_h - 4, PAPER_DK)

    # ---- mid cards (2 rows x 5), also measured before drawing
    cw2 = (PW - 52 - 4 * 12) / 5
    c_scene = 44
    c_font, c_cap, c_lh = "lora_b", 10.5, 13.3   # serif card headlines
    card_meas = []
    for st in CARDS:
        hl = wrap_text(st[3], c_font, c_cap, cw2 - 2)[:2]
        fl = wrap_text(st[4], "arimo_r", 7.2, cw2 - 2)[:3]
        card_meas.append((hl, fl))

    def card_h_of(m):
        hl, fl = m
        return (c_scene + 5 + 8 + len(hl) * c_lh + 3 + len(fl) * 9.65
                + 3 + 11)

    card_h = max(card_h_of(m) for m in card_meas)
    cards_y = hy + hero_h + 10
    for row in range(2):
        cy = cards_y + row * (card_h + 8)
        for coln in range(5):
            idx = row * 5 + coln
            if idx >= len(CARDS):
                break
            num, reg, place, head, fact, src, cert, scene = CARDS[idx]
            hl, fl = card_meas[idx]
            x = 26 + coln * (cw2 + 12)
            set_clip(x, cy, cw2, c_scene)
            SCENE_FN[scene](x, cy, cw2, c_scene)
            full_clip()
            fill_rect(x, cy, cw2, 1.1, INK)
            fill_rect(x, cy + c_scene - 1.1, cw2, 1.1, INK)
            fill_rect(x, cy, 1.1, c_scene, INK)
            fill_rect(x + cw2 - 1.1, cy, 1.1, c_scene, INK)
            badge(x + 4, cy + 4, num, RCOL[reg])
            yy = cy + c_scene + 5
            draw_text(x, yy, 6.1, place, RCOL[reg], "arimo_b", 0.3)
            yy += 8
            for ln in hl:
                draw_text(x, yy, c_cap, ln, INK, c_font)
                yy += c_lh
            yy += 3
            for ln in fl:
                draw_text(x, yy, 7.2, ln, INK, "arimo_r")
                yy += 9.65
            yy += 3
            draw_text(x, yy + 1.5, 6.0, src.upper(), GREY, "arimo_b", 0.3)
            chw = text_width(cert, "arimo_b", 5.6, 0.4) + 6
            fill_rect(x + cw2 - chw, yy, chw, 9.5, CHIP_COL[cert])
            draw_text(x + cw2 - chw + 3, yy + 1.9, 5.6, cert, WHITE, "arimo_b", 0.4)

    # ---- bottom band: map + date check (left), briefs (right).
    # Its top edge follows from the measured hero/card heights above.
    by = cards_y + 2 * card_h + 8 + 9
    mx, mw, mh = 26, 308, 132
    fill_rect(mx, by, mw, mh, SEA)
    # graticule
    for lon in range(-150, 180, 30):
        gx = mx + (lon + 168) / 360 * mw
        fill_rect(gx, by, 0.5, mh, PAPER_DK)
    for lat in range(-30, 75, 30):
        gy = by + (84 - lat) / 142 * mh
        fill_rect(mx, gy, mw, 0.5, PAPER_DK)
    set_clip(mx, by, mw, mh)
    for poly in MAP_POLYS:
        pts = [(mx + (lo + 168) / 360 * mw, by + (84 - la) / 142 * mh)
               for (lo, la) in poly]
        fill_poly(pts, LAND)
    full_clip()
    fill_rect(mx, by, mw, 1.1, INK)
    fill_rect(mx, by + mh - 1.1, mw, 1.1, INK)
    fill_rect(mx, by, 1.1, mh, INK)
    fill_rect(mx + mw - 1.1, by, 1.1, mh, INK)
    fill_rect(mx + 6, by + 5, 96, 13, TEAL_DK)
    draw_text(mx + 10, by + 8.2, 7.6, TEXT["map_label"], WHITE, "franklin_b", 0.3)
    # display numbers: heroes+cards keep theirs; briefs renumber after drops
    kept = [b for b in BRIEFS if b[0] not in DROP_BRIEFS]
    disp = {}
    nxt = 14
    for b in kept:
        disp[b[0]] = nxt
        nxt += 1
    story_region = {}
    for st in HEROES:
        story_region[st[0]] = st[1]
    for st in CARDS:
        story_region[st[0]] = st[1]
    for st in BRIEFS:
        story_region[st[0]] = st[1]
    pinpos = pin_positions(mw, mh)
    pinlist = []
    for orig, (pxr, pyr, txr, tyr) in pinpos.items():
        dn = orig if orig < 14 else disp.get(orig)
        if dn is None:
            continue
        pinlist.append((orig, dn, mx + pxr, by + pyr,
                        mx + txr, by + tyr))
    # pass 1: every leader line and anchor dot goes down FIRST. A pin
    # nudged off its city keeps a hairline leader back to a dot on the
    # true point, so the geography stays honest — but cities are
    # shared, so many leaders start at, or cross, another pin's face.
    for (orig, dn, px, py, tx, ty) in pinlist:
        if abs(px - tx) > 2.5 or abs(py - ty) > 2.5:
            line(tx, ty, px, py, 0.8, NAVY)
            fill_circle(tx, ty, 1.3, NAVY)
    # pass 2: every pin is painted AFTER all the leaders, as an opaque
    # disc (region-colour ring, white face, navy number). Whatever a
    # leader does underneath — start at this pin's centre, cross its
    # face — the white face covers it, so no line can ever strike
    # through a number.
    for (orig, dn, px, py, tx, ty) in pinlist:
        fill_circle(px, py, 5.9, RCOL[story_region[orig]])
        fill_circle(px, py, 4.7, WHITE)
        draw_text(px, py - 2.9, 5.9, str(dn), NAVY, "arimo_b", align="c")
    # date check (box sized so the last line clears the bottom rule
    # with real padding, not a hair's breadth)
    dy = by + mh + 8
    fill_rect(mx, dy, mw, 61, PAPER)
    fill_rect(mx, dy, mw, 1.6, RUST)
    fill_rect(mx, dy + 59.4, mw, 1.6, RUST)
    fill_rect(mx, dy, 1.6, 61, RUST)
    fill_rect(mx + mw - 1.6, dy, 1.6, 61, RUST)
    draw_text(mx + 8, dy + 5.5, 7.0, TEXT["datecheck"],
              RUST, "arimo_b", 0.3)
    yy = dy + 18
    for item in DATE_CHECK:
        draw_text(mx + 8, yy, 6.7, "· " + item, INK, "arimo_r")
        yy += 10.2

    # briefs: 3 columns. Each brief is measured first, then the run is
    # split into three contiguous groups whose heights balance, so the
    # tallest column is as short as the content allows.
    bx0 = 346
    bw2 = (PW - 26 - bx0 - 2 * 12) / 3
    draw_text(bx0, by - 2, 12.5, TEXT["briefs_head"], INK, "franklin_xb")
    draw_text(bx0 + text_width(TEXT["briefs_head"], "franklin_xb", 12.5) + 8,
              by + 0.5, 9.5, TEXT["briefs_more"], TEAL_DK, "franklin_b")
    draw_text(PW - 26, by + 1.5, 6.0, TEXT["briefs_note"], GREY,
              "arimo_b", 0.2, "r")
    hline(bx0, by + 15, PW - 26 - bx0, 1.6, INK)

    def brief_flow(b):
        """Wrap a brief's body, then flow its source tag (set one size
        down, in grey bold) onto the end of the last line, spilling to
        a short extra line only when it cannot fit. The certainty is
        part of the tag only when it differs from the briefs' stated
        default (see the header note). Returns [(body, tag), ...]."""
        cert = b[4] if len(b) > 4 else TEXT["brief_default_cert"]
        suffix = "· " + b[3]
        if cert != TEXT["brief_default_cert"]:
            suffix += " · " + cert
        lines = wrap_text(b[2], "arimo_r", 6.6, bw2 - 14)[:3]
        segs = [(ln, "") for ln in lines]
        cur_w = text_width(lines[-1], "arimo_r", 6.6)
        seg = ""
        for word in suffix.split():
            add = " " + word
            ww = text_width(add, "arimo_b", 5.9, 0.1)
            if cur_w + ww <= bw2 - 16:
                seg += add
                cur_w += ww
            else:
                segs[-1] = (segs[-1][0], seg)
                segs.append(("", word))
                seg = word
                cur_w = text_width(word, "arimo_b", 5.9, 0.1)
        segs[-1] = (segs[-1][0], seg)
        return segs

    brief_meas = []
    for b in kept:
        lines = brief_flow(b)
        brief_meas.append((b, lines, len(lines) * 8.4 + 2.5))
    pref = [0.0]
    for (_b, _l, bh) in brief_meas:
        pref.append(pref[-1] + bh)
    n_b = len(brief_meas)
    split = (n_b // 3, 2 * n_b // 3)
    best = None
    for i1 in range(1, n_b - 1):
        for i2 in range(i1 + 1, n_b):
            tallest = max(pref[i1], pref[i2] - pref[i1], pref[n_b] - pref[i2])
            if best is None or tallest < best:
                best, split = tallest, (i1, i2)
    brief_cols = [brief_meas[:split[0]], brief_meas[split[0]:split[1]],
                  brief_meas[split[1]:]]
    brief_bottom = by + 22
    for ci in range(3):
        x = bx0 + ci * (bw2 + 12)
        yy = by + 22
        first = True
        for b, lines, bh in brief_cols[ci]:
            orig, reg, text, src = b[0], b[1], b[2], b[3]
            dn = disp[orig]
            if not first:
                # a hairline in the gap keeps one brief from the next
                fill_rect(x, yy - 2.7, bw2, 0.7, (208, 200, 174))
            first = False
            draw_text(x, yy, 7.2, str(dn), RCOL[reg], "franklin_b")
            ly = yy
            for (body_part, seg) in lines:
                xoff = x + 14
                if body_part:
                    draw_text(xoff, ly, 6.6, body_part, INK, "arimo_r")
                    xoff += text_width(body_part, "arimo_r", 6.6)
                if seg:
                    draw_text(xoff, ly + 0.7, 5.9, seg, GREY, "arimo_b", 0.1)
                ly += 8.4
            yy += bh
        brief_bottom = max(brief_bottom, yy)

    if os.environ.get("LEDGER_DEBUG"):
        print(f"layout: heroes {hy}..{hy + hero_h:.0f}  cards "
              f"{cards_y}..{cards_y + 2 * card_h + 8:.0f}  bottom {by}  "
              f"briefs end {brief_bottom:.0f}  datecheck ends "
              f"{dy + 61:.0f}  (footer {PW - 26})")

    # ---- footer (fitted, so the certainty legend can never clip)
    fsz = fit_size(TEXT["footer"], "arimo_b", 6.4, PW - 52, 0.3, floor=5.0)
    draw_text(PW / 2, PW - 26, fsz, TEXT["footer"], GREY, "arimo_b", 0.3, "c")


def write_png(path):
    # box downsample SS x SS
    out = bytearray(PW * PW * 3)
    for yy in range(PW):
        for xx in range(PW):
            r = g = b = 0
            for dy in range(SS):
                off = ((yy * SS + dy) * W + xx * SS) * 3
                for dx in range(SS):
                    o = off + dx * 3
                    r += FB[o]
                    g += FB[o + 1]
                    b += FB[o + 2]
            n = SS * SS
            o2 = (yy * PW + xx) * 3
            out[o2] = r // n
            out[o2 + 1] = g // n
            out[o2 + 2] = b // n
    raw = bytearray()
    for yy in range(PW):
        raw.append(0)
        raw += out[yy * PW * 3:(yy + 1) * PW * 3]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        c += struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        return c

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", PW, PW, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 6))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    build()
    outdir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    if not os.path.isdir(outdir):
        outdir = "."
    path = os.path.join(outdir, "entry.png")
    n = write_png(path)
    print(f"wrote {path} ({n} bytes)")


if __name__ == "__main__":
    main()

