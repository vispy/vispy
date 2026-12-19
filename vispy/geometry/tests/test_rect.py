# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.

import pytest

from vispy.geometry import Rect


@pytest.mark.parametrize(
    "rect",
    [
        Rect((0, 0), (10, 20)),
        Rect((0, 0), (10, 20)).flipped(),
        Rect((0, 0), (10, 20)).flipped(x=True, y=False),
        Rect((0, 0), (10, 20)).flipped(x=True, y=True),
        Rect((10, 20), (-10, -20)),
    ],
)
@pytest.mark.parametrize(
    ("point", "expected"),
    [
        ((5, 5), True),
        ((0, 0), True),
        ((10, 20), True),
        ((-1, 5), False),
        ((11, 5), False),
        ((5, -1), False),
        ((5, 21), False),
    ],
)
def test_rect_contains(rect, point, expected):
    assert rect.contains(*point) is expected


@pytest.mark.parametrize("flip_x", [False, True])
@pytest.mark.parametrize("flip_y", [False, True])
@pytest.mark.parametrize(
    ("padding", "expected"),
    [
        (2, Rect(3, 5, 6, 16)),
        (-2, Rect(-1, 1, 14, 24)),
    ],
)
def test_rect_padded(flip_x, flip_y, padding, expected):
    rect = Rect(1, 3, 10, 20).flipped(x=flip_x, y=flip_y)
    assert rect.padded(padding) == expected.flipped(x=flip_x, y=flip_y)
