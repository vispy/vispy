# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.
import numpy as np
import pytest

from vispy.geometry.isocurve import isocurve


@pytest.mark.parametrize('dtype', [np.uint8, np.uint16, np.int8])
def test_isocurve_integer_data(dtype):
    # the neighbour differences don't fit in the integer types
    data = np.array([[100, -100], [100, -100]] if dtype == np.int8
                    else [[200, 10], [200, 10]], dtype=dtype)
    expected = isocurve(data.astype(float), 20)

    np.testing.assert_allclose(isocurve(data, 20), expected)
