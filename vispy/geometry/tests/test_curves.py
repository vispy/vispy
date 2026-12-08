# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.
from numpy.testing import assert_allclose

from vispy.testing import run_tests_if_main
from vispy.geometry.curves import curve3_bezier, curve4_bezier


def test_bezier_collinear():
    """Test Bezier curves whose control points lie on a straight line"""
    assert_allclose(curve3_bezier((0, 0), (1, 0), (2, 0)), [[0, 0], [2, 0]])
    assert_allclose(curve4_bezier((0, 0), (1, 1), (2, 2), (3, 3)),
                    [[0, 0], [3, 3]])


run_tests_if_main()
