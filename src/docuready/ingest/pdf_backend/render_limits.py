"""Shared pixel-budget policy for rendering untrusted PDF pages."""

from __future__ import annotations

import math

MAX_RENDER_DIMENSION_PX = 5000
MIN_RENDER_DPI = 72


def safe_render_dpi(
    width_pt: float,
    height_pt: float,
    requested_dpi: int,
    *,
    max_dimension_px: int = MAX_RENDER_DIMENSION_PX,
    min_dpi: int = MIN_RENDER_DPI,
) -> int | None:
    """Return a DPI that keeps both raster dimensions within the pixel budget.

    PDF page dimensions are expressed in points (1 point = 1/72 inch). The
    previous guards compared those point values directly with a pixel limit,
    which allowed intermediate-sized pages to allocate rasters far larger than
    intended. This helper computes against the actual rendered pixel scale.

    None means the page cannot be safely rendered without dropping below
    min_dpi; callers must fail closed before allocating a pixmap.
    """
    try:
        width = float(width_pt)
        height = float(height_pt)
        requested = int(requested_dpi)
        max_px = int(max_dimension_px)
        minimum = int(min_dpi)
    except (TypeError, ValueError, OverflowError):
        return None

    if (
        not math.isfinite(width)
        or not math.isfinite(height)
        or width <= 0.0
        or height <= 0.0
        or requested <= 0
        or max_px <= 0
        or minimum <= 0
    ):
        return None

    longest_side_pt = max(width, height)
    maximum_safe_dpi = math.floor((max_px * 72.0) / longest_side_pt)
    effective_dpi = min(requested, maximum_safe_dpi)

    # Account for rasterizer rounding at the pixel boundary.
    while (
        effective_dpi >= minimum
        and math.ceil((longest_side_pt * effective_dpi) / 72.0) > max_px
    ):
        effective_dpi -= 1

    return effective_dpi if effective_dpi >= minimum else None
