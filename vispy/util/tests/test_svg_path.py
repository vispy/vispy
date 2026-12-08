# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.

from io import StringIO

import numpy as np
import pytest

from vispy.util.svg import Document


@pytest.mark.parametrize('smooth, explicit', [
    ('T8 0', 'Q6 -4 8 0'),
    ('t4 0', 'Q6 -4 8 0'),
    ('T8 0 12 1 16 -1', 'Q6 -4 8 0 Q10 4 12 1 Q14 -2 16 -1'),
    ('t4 0 4 1 4 -2', 'Q6 -4 8 0 Q10 4 12 1 Q14 -2 16 -1'),
])
def test_smooth_quadratic_endpoints(smooth, explicit):
    svg = StringIO('<svg xmlns="http://www.w3.org/2000/svg" width="20" height="10">'
                   f'<path d="M0 0 Q2 4 4 0 {smooth}"/>'
                   f'<path d="M0 0 Q2 4 4 0 {explicit}"/></svg>')
    actual, expected = Document(svg).paths
    np.testing.assert_array_equal(actual.vertices[0][0], expected.vertices[0][0])
