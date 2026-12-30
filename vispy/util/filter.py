# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.

import numpy as np


def gaussian_filter(data, sigma):
    """
    Drop-in replacement for scipy.ndimage.gaussian_filter.

    (note: results are only approximately equal to the output of
     gaussian_filter)
    """
    if np.isscalar(sigma):
        sigma = (sigma,) * data.ndim

    baseline = data.mean()
    filtered = data - baseline
    for ax in range(data.ndim):
        s = float(sigma[ax])
        if s == 0:
            continue

        # generate 1D gaussian kernel
        ksize = max(int(s * 6), 1)
        x = np.arange(-ksize, ksize + 1)
        kernel = np.exp(-x**2 / (2*s**2))
        kernel /= kernel.sum()
        kshape = [1, ] * data.ndim
        kshape[ax] = len(kernel)
        kernel = kernel.reshape(kshape)

        # convolve as product of FFTs
        shape = data.shape[ax] + 2 * ksize
        filtered = np.fft.irfft(np.fft.rfft(filtered, shape, axis=ax) *
                                np.fft.rfft(kernel, shape, axis=ax),
                                shape, axis=ax)

        # clip off extra data
        sl = [slice(None)] * data.ndim
        sl[ax] = slice(ksize, ksize + data.shape[ax])
        filtered = filtered[tuple(sl)]
    return filtered + baseline
