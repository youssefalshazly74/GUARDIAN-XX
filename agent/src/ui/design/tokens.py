"""Design tokens (`.claude/phase3/UX_DESIGN_SYSTEM.md` §2–§4, §7). Logical px; fonts in points.

Contrast figures are the measured ones in the design system; changing a colour here means
re-measuring it there.
"""

# ---------------------------------------------------------------- colour (§2)
BG_WINDOW = "#F4F6F5"
BG_RAIL = "#EAF0ED"
SURFACE = "#FFFFFF"
BORDER = "#D5DCD8"            # decorative hairlines only
BORDER_STRONG = "#8C9792"     # field and control outlines (3.02:1)
TEXT_PRIMARY = "#14201B"
TEXT_SECONDARY = "#46534D"
TEXT_TERTIARY = "#5F6B66"
TEXT_DISABLED = "#8A948F"
BRAND = "#1B5648"
BRAND_HOVER = "#174A3E"
BRAND_PRESSED = "#123A31"
BRAND_TINT = "#E3EFEB"
MINT = "#57C2A6"              # brand mark and decorative rules only — never text, never a boundary
FOCUS = "#0B5CAD"
NAV_HOVER = "#E0E8E4"
PRESSED_NEUTRAL = "#E3E8E5"
DISABLED_FILL = "#C9D2CE"

# Status: (foreground, tint) — always with a shape and a word, never colour alone.
MEASURING = ("#17663F", "#E2F2E8")
PAUSED = ("#8A4B00", "#FFF1DB")
NOT_MEASURING = ("#4A5560", "#ECEFF2")
ERROR = ("#B3261E", "#FCE8E6")
INFO = ("#0B5CAD", "#E6F0FA")
SUCCESS = ("#17663F", "#E2F2E8")

# ---------------------------------------------------------------- typography (§3)
FAMILY = "Segoe UI"
FAMILY_SEMIBOLD = "Segoe UI Semibold"
ICON_FAMILY = "Segoe MDL2 Assets"
FONTS = {
    # name: (family, size in points)
    "display": (FAMILY_SEMIBOLD, 20),
    "title": (FAMILY_SEMIBOLD, 15),
    "heading": (FAMILY_SEMIBOLD, 11),
    "body": (FAMILY, 10),
    "body_strong": (FAMILY_SEMIBOLD, 10),
    "small": (FAMILY, 9),
    # Content-area scale for the information pages (post-Phase-8 redesign, 2026-10-18). Controls, forms, rails and
    # footers keep "body" 10 so their layout tests are unaffected. Whole point sizes only.
    "lead": (FAMILY, 12),
    "section": (FAMILY_SEMIBOLD, 12),
    "reading": (FAMILY, 11),
    "reading_strong": (FAMILY_SEMIBOLD, 11),
    # Second redesign (2026-10-19): hero text for the page-level headline and lead of a screen. These two grow in a wide
    # window (SPACIOUS_FONTS, switched by Design.set_window_width); every other font is fixed.
    "hero": (FAMILY_SEMIBOLD, 24),
    "hero_lead": (FAMILY, 12),
    "icon": (ICON_FAMILY, 12),
    "icon16": (ICON_FAMILY, 12),   # 16 px glyphs at 100 %: MDL2 at 12 pt
    "icon_small": (ICON_FAMILY, 9),
    "icon_hero": (ICON_FAMILY, 24),   # the completion mark on OB-10
}
READING_WIDTH = 560          # max line length for running text
CONTENT_MAX_WIDTH = 960      # content width cap for information/status pages (design system section 4 amended 2026-10-18)
CENTRED_WIDTH = 600          # the single centred column of OB-1 / OB-10
COLUMN_GAP = 24
WIDE_WIDTH = 1240            # content width cap of the workspace pages (Home, OB-2, OB-3, About): fills a maximized window
BAND_WIDTH = 840             # the centred column inside OB-10's full-width band
SPACIOUS_FONTS = {"hero": 30, "hero_lead": 14}   # hero sizes in a wide window (points)
SPACIOUS_UP, SPACIOUS_DOWN = 1100, 1060          # window width in logical px: switch up at / stay while

# ---------------------------------------------------------------- spacing (§4)
XS, S, M, L, XL, XXL, XXXL = 4, 8, 12, 16, 24, 32, 48
RAIL_WIDTH_APP = 216
RAIL_WIDTH_SETUP = 240
NAV_ROW_HEIGHT = 40
BUTTON_HEIGHT = 32
FOOTER_HEIGHT = 64
PAGE_PAD_X = XXL
PAGE_PAD_TOP = XL
PAGE_MAX_WIDTH = 640
FOCUS_RING = 2
FOCUS_GAP = 2

# ---------------------------------------------------------------- icons (§7) — Segoe MDL2 Assets
G_HOME = ""
G_SETTINGS = ""
G_ABOUT = ""
G_HELP = ""
G_WARNING = ""
G_ERROR = ""
G_SUCCESS = ""
G_CHECK = ""
G_START = ""
G_PAUSE = ""
G_END = ""
G_EDIT = ""
G_LOCK = ""
G_SHOW = ""
G_HIDE = ""
G_BACK = ""
G_FORWARD = ""
G_MEASURING = ""
G_NOT_MEASURING = ""
G_SHIELD = ""
G_RETRY = ""
G_QUIT = ""
G_TIME = ""
G_OPEN = ""
G_NEVER = ""
G_CHEVRON_DOWN = ""     # r6.4
G_PHONE = ""            # r6.4
G_MAIL = ""             # r6.4
G_COPY = ""             # r6.4
G_CLOSE = ""
G_PIN = "\ue718"        # 2026-10-19: Segoe MDL2 "Pin" (OB-10 tip)

# ---------------------------------------------------------------- copy used by the shell (§10, §11)
DEV_MARKER = "Development build — not connected to the study server"   # Decision 1, UXD-17
TECH_SUPPORT = "Tech Support Team"
TECH_SUPPORT_LEAD = "If GuardianX isn’t working as expected, contact the Tech Support Team."
# r6.4 REQ-TS TS-1 ("exactly as the user gave them") is SUPERSEDED by Policy P14 (security remediation
# 2026-10-21, finding N3): source code, tests and builds SHALL NOT contain personal data of real people;
# role-based contacts SHALL be used. No approved role-based route exists yet, so the contact block shows
# the explicit placeholder below and no contact is invented. When the study team supplies an approved
# role route, it goes here as (role name, role phone, role e-mail) rows -- never a person's details.
TECH_SUPPORT_CONTACT_PLACEHOLDER = "[ Tech Support Team contact route — not yet provided ]"
TECH_SUPPORT_CONTACTS = ()
