# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.
import numpy as np
import pytest
from numpy.testing import assert_allclose

from vispy.geometry import PolygonData


def _area(pts, tris):
    t = pts[tris]
    d1 = t[:, 1] - t[:, 0]
    d2 = t[:, 2] - t[:, 0]
    return 0.5 * np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]).sum()


SQUARE = np.array([[0, 0], [2, 0], [2, 2], [0, 2]], dtype=float)


@pytest.mark.parametrize("verts", [
    SQUARE,
    np.vstack([SQUARE, SQUARE[:1]]),
    np.vstack([SQUARE[:1], SQUARE]),
    np.vstack([SQUARE[:1], SQUARE, SQUARE[:1]]),
], ids=["open", "closed_at_end", "closed_at_start", "closed_both_ends"])
def test_polygon_triangulate_open_and_closed(verts):
    pts, tris = PolygonData(vertices=verts).triangulate()
    assert_allclose(_area(pts, tris), 4.0)
