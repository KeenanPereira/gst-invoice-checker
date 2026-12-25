"""Find writing so pale that a person would miss it, but software would not.

No model is needed to look: take the paper colour away, blank out a margin around all normal ink,
and see whether faint marks remain in the shape of a line of text. Only such a patch is then read.
A scan or phone photo has grain as strong as the marks, so those pages are reported as not checked.
"""
import numpy as np

GRAIN = 1.5      # a page noisier than this (typical grey levels of grain) cannot be checked
FAINTEST, INK = 3, 60


def patches(image) -> list[tuple[int, int, int, int]] | None:
    """Boxes of faint line-shaped marks, or None when the page is too grainy to tell."""
    import cv2
    paper = cv2.medianBlur(image, 31).astype(np.int16)
    contrast = np.abs(image.astype(np.int16) - paper).max(axis=2)
    if float(np.percentile(contrast, 75)) > GRAIN:
        return None
    ink = cv2.dilate((contrast >= INK).astype(np.uint8), np.ones((15, 15), np.uint8))
    # A coloured band changes the paper colour: ignore the strip where it does
    edge = np.abs(cv2.erode(paper.astype(np.uint8), np.ones((35, 35), np.uint8)).astype(np.int16)
                  - cv2.dilate(paper.astype(np.uint8), np.ones((35, 35), np.uint8)).astype(np.int16)).max(axis=2) > 8
    marks = ((contrast >= FAINTEST) & (ink == 0) & ~edge).astype(np.uint8)
    joined = cv2.morphologyEx(marks, cv2.MORPH_CLOSE, np.ones((5, 31), np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(joined)
    out = []
    for x, y, w, h, _ in stats[1:count]:
        if w >= 80 and 5 <= h <= 60 and w > 3 * h and marks[y:y + h, x:x + w].sum() >= 60:
            out.append((int(x), int(y), int(x + w), int(y + h)))
    return out


def read_patches(image, boxes, engine) -> list[str]:
    import cv2
    out = []
    for x0, y0, x1, y1 in boxes:
        crop = image[max(0, y0 - 6):y1 + 6, max(0, x0 - 6):x1 + 6].astype(np.int16)
        grey = crop.mean(axis=2)
        depth = np.abs(grey - np.median(grey))
        dark = 255 - np.clip(depth * 255 / max(1.0, depth.max()), 0, 255).astype(np.uint8)
        dark = cv2.copyMakeBorder(cv2.resize(dark, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC), 20, 20, 20, 20,
                                  cv2.BORDER_CONSTANT, value=255)
        result, _ = engine(cv2.cvtColor(dark, cv2.COLOR_GRAY2BGR), use_cls=False)
        out.append(" ".join(r[1] for r in result or []) or "(marks too faint to read)")
    return out
