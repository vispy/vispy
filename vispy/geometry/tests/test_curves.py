# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.
import pytest
from numpy.testing import assert_allclose

from vispy.testing import run_tests_if_main
from vispy.geometry.curves import curve3_bezier, curve4_bezier


@pytest.mark.parametrize("curve, points", [
    (curve3_bezier, [(0, 0), (1, 0), (2, 0)]),
    (curve4_bezier, [(0, 0), (1, 1), (2, 2), (3, 3)]),
], ids=["curve3", "curve4"])
def test_bezier_collinear(curve, points):
    """Test Bezier curves whose control points lie on a straight line"""
    assert_allclose(curve(*points), [points[0], points[-1]])


run_tests_if_main()
