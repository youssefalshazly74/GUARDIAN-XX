"""heatmap_grid — screen interaction zones (Build Spec §06, §07).

The whole point of this feature is comparability across machines. Raw pixel
coordinates mean different things on a 1366x768 laptop and a 4K display, so
nothing but the relative 10x10 cell index ever leaves the device — that is
also why Agent Briefing §4 lists "never raw pixels" as a non-negotiable.

Encoding is sparse: only cells that were actually touched appear. A typical
60-second window touches a handful of the 100 cells, so a sparse map is far
smaller than a dense 100-element array, and Build Spec §07 requires the sparse
form specifically.
"""

GRID_SIZE = 10
MAX_CELL_INDEX = GRID_SIZE * GRID_SIZE - 1


# Maps a pixel coordinate to a 0-99 grid cell index.
# Takes x/y in pixels and the screen width/height in pixels; returns an int
# cell index, row-major (row * 10 + col).
#
# The arithmetic is transcribed from Build Spec §07 unaltered. The min(9, ...)
# guards the upper edge: a click at exactly x == screen_w would otherwise
# produce column 10 and an index of 100+.
#
# There is NO corresponding lower guard in the spec, and int() truncates
# toward zero rather than flooring, so a negative coordinate does not land in
# cell 0 — it produces a negative column and a NEGATIVE cell index.
# bin_cell(-500, 100, 1920, 1080) is -2, which is outside the 0-99 bound Build
# Spec §06 states for this feature. Rather than return a value the contract
# says cannot exist, this function checks its own postcondition and raises.
# The formula is untouched for every valid input; only out-of-contract output
# is refused, loudly, instead of flowing into an epoch row.
#
# Raises ValueError on a zero or negative screen dimension, and on any
# coordinate that would bin outside 0-99. Callers that expect off-screen
# input should filter with is_on_screen() first, as build_heatmap_grid() does.
def bin_cell(x_px, y_px, screen_w, screen_h):
    if screen_w <= 0 or screen_h <= 0:
        raise ValueError(f"screen dimensions must be positive, got {screen_w}x{screen_h}")
    col = min(9, int((x_px / screen_w) * 10))
    row = min(9, int((y_px / screen_h) * 10))

    # Validate the column and row SEPARATELY, not just the combined index.
    # Checking only the final cell leaves a hole: a negative column is absorbed
    # by a positive row and lands back inside 0-99 looking perfectly ordinary.
    # bin_cell(-500, 500, 1920, 1080) gives col=-2, row=4 and a cell of 38 — a
    # click 500px off the left of the display recorded as mid-screen, which is
    # worse than the -2 it replaced because nothing about it looks wrong.
    if not 0 <= col <= 9 or not 0 <= row <= 9:
        raise ValueError(
            f"({x_px}, {y_px}) on a {screen_w}x{screen_h} screen bins to "
            f"col={col}, row={row}; both must be 0-9 for the cell index to be "
            f"meaningful under Build Spec §06's 0-{MAX_CELL_INDEX} bound"
        )
    return row * 10 + col


# Reports whether a coordinate falls inside the primary screen bounds.
# Takes x/y in pixels and the screen width/height; returns True or False.
#
# This exists because bin_cell() clamps the upper edge but has no lower clamp.
# A negative coordinate — which Windows really does produce for a monitor
# positioned to the left of the primary one — yields a negative cell index,
# not cell 0, because int() truncates toward zero rather than flooring.
# bin_cell() now refuses such a value outright, so the grid builder screens
# points with this function first and records them as anomalies rather than
# letting a whole epoch die on one stray coordinate.
def is_on_screen(x_px, y_px, screen_w, screen_h):
    return 0 <= x_px < screen_w and 0 <= y_px < screen_h


# Builds the sparse heatmap grid for one epoch.
# Takes an iterable of (x_px, y_px) points and the screen width/height;
# returns (grid, anomalies) where grid is {cell_index: count} containing only
# non-zero cells, and anomalies is a list of strings.
#
# Off-screen points are counted as anomalies and excluded from the grid rather
# than folded into cell 0 or cell 99. Which event types feed this — clicks
# only, or clicks plus movement — is decided by the epoch aggregator in
# Phase 1; this function deliberately takes plain points so that decision
# lives in one place.
def build_heatmap_grid(points, screen_w, screen_h):
    grid = {}
    anomalies = []
    for x_px, y_px in points:
        if not is_on_screen(x_px, y_px, screen_w, screen_h):
            anomalies.append(f"point ({x_px}, {y_px}) outside {screen_w}x{screen_h} screen bounds")
            continue
        cell = bin_cell(x_px, y_px, screen_w, screen_h)
        grid[cell] = grid.get(cell, 0) + 1
    return grid, anomalies
