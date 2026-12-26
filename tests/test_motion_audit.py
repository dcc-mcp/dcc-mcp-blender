"""Synthetic, grid-exact motion witnesses for the isolated screening worker."""

import numpy as np
import pytest

from dcc_mcp_blender._motion_worker import GRID, screen


def triangle(z=0):
    return np.array([[[-4, -4, z - 1], [4, -4, z + 1], [0, 4, z]]], dtype=np.int64) * (1 << 24)


def check(first, last, limit=100):
    stats = dict(pair_tests=0, box_tests=0, potential_pairs=0, examples=[])
    screen(first, last, 5, ["plane"], stats, limit)
    return stats


def test_moving_collider_crosses_between_clear_endpoints():
    first = [triangle(), triangle(-2)]
    last = [triangle(), triangle(6)]
    for sample in (first, last):
        assert not check(sample, sample)["potential_pairs"]
    result = check(first, last)
    assert result["potential_pairs"] == 1
    lo, hi = result["examples"][0]["window"]
    assert lo <= 0.25 <= hi and hi - lo == 1 / 4096


def test_close_parallel_slide_and_static():
    first = [triangle() + [0, 0, 1 << 18], triangle()]
    last = [first[0] + [0, 1 << 20, 0], triangle()]
    for sample in (first, last):
        result = check(first, sample, 1)
        assert result["pair_tests"] == 1
        assert not result["potential_pairs"]


def test_unresolved_and_budgets():
    coincident = [triangle(), triangle()]
    assert check(coincident, coincident)["potential_pairs"] == 1
    with pytest.raises(ValueError, match="pair_budget"):
        check(coincident, coincident, 1)
    many = [np.repeat(triangle(), 23000, axis=0)] * 2
    with pytest.raises(ValueError, match="box_budget"):
        check(many, many)
    wide = [many[0], triangle()]
    with pytest.raises(ValueError, match="batch_budget"):
        check(wide, wide)


def test_seeded_midpoint_contacts_are_never_clear():
    rng = np.random.default_rng(522)
    for _ in range(20):
        center, delta, other = rng.integers(-(1 << 35), 1 << 35, (3, 1, 3, 3))
        result = check([center - delta, center - other], [center + delta, center + other], 10000)
        assert result["potential_pairs"] == 1


def test_small_panel_against_sloped_barrier():
    # At x=-1/2 the height x/4 is reached at (13-1)/(13+10).
    barrier = triangle() * (GRID // (1 << 26)) // 128
    panel = np.array([[[-1, -1, 0], [1, -1, 0], [0, 1, 0]]], dtype=np.int64) * (GRID // 256)
    hit = check([panel - [0, 0, 13 * (GRID // 1024)], barrier], [panel + [0, 0, 10 * (GRID // 1024)], barrier])
    lo, hi = hit["examples"][0]["window"]
    assert lo <= 12 / 23 <= hi
