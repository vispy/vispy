# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.
"""Shared definitions for the complex-valued visuals (ComplexImage, ComplexVolume).

Complex data is stored in an rg32f texture, where:
  data.r contains the real component
  data.g contains the imaginary component

Each complex mode defines:
  * COMPLEX_TO_SCALAR: the scalar the mode is "about". ``clim``, ``gamma`` and
    the volume ``threshold`` apply to it, and volume rendering methods compare
    samples with it (mip, minip, attenuated_mip, iso threshold and gradients).
    The phase modes use the magnitude: the strongest voxel wins and is then
    colored by its phase, and isosurfaces are magnitude isosurfaces. This also
    means gradients never have to deal with the phase wrapping around at +/- pi.
  * COMPLEX_COLORMAP_INPUT: the colormap input (normalized to [0, 1]) and an
    opacity factor. The phase is always mapped from its full (-pi, pi] range,
    never windowed by clim or gamma.
  * COMPLEX_AVERAGE_SAMPLE: the value accumulated by the volume 'average' method.
"""

import numpy as np

from ..color import Colormap

_PHASE = """
    // atan(0, 0) is undefined, so map null samples to 0 explicitly
    float phase = (c.r == 0.0 && c.g == 0.0) ? 0.0 : atan(c.g, c.r);
    float phase_norm = (phase + 3.14159265358979) / 6.28318530717959;
"""
_NORMALIZE = """
    s = clamp(s, min(clim.x, clim.y), max(clim.x, clim.y));
    s = pow((s - clim.x) / (clim.y - clim.x), gamma);
"""

_REAL = "float cplx_real(vec4 c) { return c.r; }"
_IMAG = "float cplx_imag(vec4 c) { return c.g; }"
_MAG = "float cplx_mag(vec4 c) { return length(c.rg); }"

COMPLEX_TO_SCALAR = {
    "real": _REAL,
    "imaginary": _IMAG,
    "magnitude": _MAG,
    "phase": _MAG,
    "phase_magnitude": _MAG,
}

# signature: vec2 f(vec4 raw, vec2 clim, float gamma) -> (colormap input, opacity)
COMPLEX_COLORMAP_INPUT = {
    "real": (
        "vec2 cplx_cmap_real(vec4 c, vec2 clim, float gamma) {"
        "    float s = c.r;" + _NORMALIZE +
        "    return vec2(s, 1.0);"
        "}"
    ),
    "imaginary": (
        "vec2 cplx_cmap_imag(vec4 c, vec2 clim, float gamma) {"
        "    float s = c.g;" + _NORMALIZE +
        "    return vec2(s, 1.0);"
        "}"
    ),
    "magnitude": (
        "vec2 cplx_cmap_mag(vec4 c, vec2 clim, float gamma) {"
        "    float s = length(c.rg);" + _NORMALIZE +
        "    return vec2(s, 1.0);"
        "}"
    ),
    "phase": (
        "vec2 cplx_cmap_phase(vec4 c, vec2 clim, float gamma) {" + _PHASE +
        "    return vec2(phase_norm, 1.0);"
        "}"
    ),
    "phase_magnitude": (
        "vec2 cplx_cmap_phase_mag(vec4 c, vec2 clim, float gamma) {" + _PHASE +
        "    float s = length(c.rg);" + _NORMALIZE +
        "    return vec2(phase_norm, s);"
        "}"
    ),
}

# real, imaginary and the phase modes average the complex values directly,
# which is linear for real/imaginary and a magnitude-weighted circular mean for
# the phase. Magnitude averages |z| (mean(|z|)) rather than the complex values
# (which would give |mean(z)|); storing it in the real channel keeps
# length(c.rg) == |z| so the other hooks need no special casing.
_AVG_IDENTITY = "vec4 cplx_avg_identity(vec4 c) { return c; }"
COMPLEX_AVERAGE_SAMPLE = {
    "real": _AVG_IDENTITY,
    "imaginary": _AVG_IDENTITY,
    "magnitude": "vec4 cplx_avg_mag(vec4 c) { return vec4(length(c.rg), 0.0, 0.0, c.a); }",
    "phase": _AVG_IDENTITY,
    "phase_magnitude": _AVG_IDENTITY,
}

# CPU equivalent of COMPLEX_TO_SCALAR, used for clim and threshold defaults
CPU_COMPLEX_TO_SCALAR = {
    "real": np.real,
    "imaginary": np.imag,
    "magnitude": np.abs,
    "phase": np.abs,
    "phase_magnitude": np.abs,
}

COMPLEX_MODES = frozenset(COMPLEX_TO_SCALAR)
PHASE_MODES = ("phase", "phase_magnitude")

# cyclic hue colormap: the first and last colors are identical, so there is no
# discontinuity at the +/- pi boundary of the phase
PHASE_CMAP = Colormap(
    np.array([[1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 1, 1],
              [0, 0, 1], [1, 0, 1], [1, 0, 0]], dtype=np.float32)
)

def check_complex_mode(value):
    if value not in COMPLEX_MODES:
        raise ValueError(
            f'complex_mode must be one of {", ".join(sorted(COMPLEX_MODES))}, '
            f'not {value!r}'
        )


def default_complex_cmap(complex_mode, default):
    """Return the default colormap for a complex mode."""
    return PHASE_CMAP if complex_mode in PHASE_MODES else default


def convert_complex_to_float_view(complex_arr):
    """Return a float32 view of shape ``complex_arr.shape + (2,)`` (real, imag)."""
    # turn complex128 into complex64 if needed
    complex64_arr = complex_arr.astype(np.complex64, copy=False)
    return complex64_arr.view(dtype=np.float32).reshape(complex64_arr.shape + (2,))


def complex_scalar(data, complex_mode):
    """CPU equivalent of the scalar the shaders use for ``complex_mode``."""
    return CPU_COMPLEX_TO_SCALAR[complex_mode](data)


def complex_clim(data, complex_mode):
    scalar = complex_scalar(data, complex_mode)
    return (float(scalar.min()), float(scalar.max()))
