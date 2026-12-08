# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.
import numpy as np
from numpy.testing import assert_allclose

from vispy.geometry import PolygonData


def _area(pts, tris):
    t = pts[tris]
    d1 = t[:, 1] - t[:, 0]
    d2 = t[:, 2] - t[:, 0]
    return 0.5 * np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]).sum()


def test_polygon_triangulate_open_and_closed():
    square = np.array([[0, 0], [2, 0], [2, 2], [0, 2]], dtype=float)
    for verts in (square,
                  np.vstack([square, square[:1]]),
                  np.vstack([square[:1], square]),
                  np.vstack([square[:1], square, square[:1]])):
        pts, tris = PolygonData(vertices=verts).triangulate()
        assert_allclose(_area(pts, tris), 4.0)
