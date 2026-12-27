# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.
import numpy as np
import pytest
from numpy.testing import assert_allclose

from vispy.geometry.isosurface import isosurface


@pytest.mark.parametrize('dtype, low, high, level, radius', [
    (np.uint8, 0, 255, 127.5, 0.5),
    (np.uint16, 0, 60000, 15000, 0.75),
    (np.int16, -30000, 30000, 0, 0.5),
    (np.int64, -2**61 - 1, -2**61 + 3, -2**61, 0.75),
    (np.uint64, 2**63 - 1, 2**63 + 1, 2**63, 0.5),
    (np.bool_, False, True, 0.5, 0.5),
    (np.float32, 0, 255, 127.5, 0.5),
])
def test_isosurface_edge_interpolation(dtype, low, high, level, radius):
    """Check all six edge crossings around a single bright voxel."""
    data = np.full((3, 3, 3), low, dtype=dtype)
    data[1, 1, 1] = high
    vertices, faces = isosurface(data, level)

    assert faces.shape == (8, 3)
    expected = 1 + radius * np.vstack([np.eye(3), -np.eye(3)])
    assert_allclose(sorted(map(tuple, vertices)), sorted(map(tuple, expected)))
