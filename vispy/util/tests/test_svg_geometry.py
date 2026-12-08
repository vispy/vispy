# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.

import pytest

from vispy.util.svg import geometry


@pytest.mark.parametrize('func, points', [
    (geometry.quadratic, ((0, 0), (1, 0), (2, 0))),
    (geometry.quadratic, ((0, 0), (1, 1), (2, 2))),
    (geometry.quadratic, ((0, 0), (0, 1), (0, 2))),
    (geometry.cubic, ((0, 0), (1, 0), (2, 0), (3, 0))),
    (geometry.cubic, ((0, 0), (1, 1), (2, 2), (3, 3))),
    (geometry.cubic, ((0, 0), (0, 1), (0, 2), (0, 3))),
], ids=['quadratic_horizontal', 'quadratic_diagonal', 'quadratic_vertical',
        'cubic_horizontal', 'cubic_diagonal', 'cubic_vertical'])
def test_bezier_collinear(func, points):
    """A curve with control points on a straight line returns its endpoints."""
    assert func(*points) == [points[0], points[-1]]
