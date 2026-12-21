# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.

import numpy as np
import pytest

from vispy.visuals.line import LineVisual
from vispy.visuals.line.line import _AggLineVisual


def test_agg_line_supports_2d_and_3d():
    """Test that agg line method supports both 2D and 3D coordinates."""
    pos_2d = np.array([[0, 0], [1, 1], [2, 0]], dtype=np.float32)
    pos_3d = np.array([[0, 0, 0], [1, 1, 1], [2, 0, -1]], dtype=np.float32)
    color = np.array([1.0, 1.0, 1.0, 1.0], dtype=np.float32)

    line2d = LineVisual(pos=pos_2d, method='agg')
    assert line2d.method == 'agg'

    line3d = LineVisual(pos=pos_3d, method='agg')
    assert line3d.method == 'agg'

    v2d, idx2d = _AggLineVisual._agg_bake(pos_2d, color)
    v3d, idx3d = _AggLineVisual._agg_bake(pos_3d, color)
    assert v2d['a_position'].shape[1] == 3
    assert v3d['a_position'].shape[1] == 3
    assert len(idx2d) == len(idx3d)

    with pytest.raises(ValueError, match="Line method 'agg' requires 2D or 3D coordinates"):
        _AggLineVisual._agg_bake(np.zeros((2, 4), dtype=np.float32), color)
