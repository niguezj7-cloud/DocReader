"""Shared colour palette (RGBA tuples) for the DocReader UI."""
BG = (.047, .055, .078, 1)
SURFACE = (.082, .094, .129, 1)
SURFACE2 = (.125, .141, .192, 1)
SURFACE_HI = (.18, .20, .27, 1)
BORDER = (.22, .25, .33, 1)
TEXT = (.93, .94, .97, 1)
MUTED = (.60, .64, .72, 1)
ACCENT = (.42, .52, 1, 1)
ACCENT_SOFT = (.70, .77, 1, 1)
ACCENT_DIM = (.20, .26, .48, 1)

BADGES = {
    "PDF": (.98, .45, .45, 1),
    "DOCX": (.40, .64, 1, 1),
    "DOC": (.40, .64, 1, 1),
    "XLSX": (.36, .82, .56, 1),
    "XLS": (.36, .82, .56, 1),
    "CSV": (.36, .82, .56, 1),
    "PPTX": (1, .64, .30, 1),
    "PPT": (1, .64, .30, 1),
}


def badge_color(ext):
    return list(BADGES.get(ext.upper(), (.70, .60, 1, 1)))
