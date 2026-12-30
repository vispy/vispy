# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.
import numpy as np
import pytest

from vispy.util.filter import gaussian_filter


@pytest.mark.parametrize('size', [20, 21])
@pytest.mark.parametrize('sigma', [0.1, 1, 2, 5])
def test_gaussian_filter_impulse(size, sigma):
    data = np.zeros(size)
    data[10] = 1

    # zero padded convolution around the mean, with a normalized kernel
    x = np.arange(-40, 41)
    kernel = np.exp(-x**2 / (2 * sigma**2))
    kernel /= kernel.sum()
    expected = np.convolve(data - data.mean(), kernel)[40:40 + size]

    np.testing.assert_allclose(gaussian_filter(data, sigma),
                               expected + data.mean(), atol=1e-6)
