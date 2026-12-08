# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.

from vispy.geometry import Rect


def test_rect_contains():
    rect = Rect((0, 0), (10, 20))
    assert rect.contains(5, 5)
    assert rect.contains(0, 0)
    assert rect.contains(10, 20)
    assert not rect.contains(-1, 5)
    assert not rect.contains(5, 21)


def test_rect_contains_negative_size():
    rect = Rect((0, 0), (10, 20))
    for flipped in (rect.flipped(), rect.flipped(x=True, y=False),
                    rect.flipped(x=True, y=True), Rect((10, 20), (-10, -20))):
        assert flipped.contains(5, 5)
        assert flipped.contains(0, 0)
        assert flipped.contains(10, 20)
        assert not flipped.contains(-1, 5)
        assert not flipped.contains(5, 21)
