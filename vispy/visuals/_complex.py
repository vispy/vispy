# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.
"""Shared definitions for the complex visuals (ComplexImage, ComplexVolume).

Complex data is stored in an rg32f texture, where:
- data.r contains the real component
- data.g contains the imaginary component

The complex modes are implemented by GLSL functions shared by all modes, where
the mode is selected via the $mode template variable (a uniform), to avoid
shader recompilation whenever mode is switched (and keep the branching simpler).

COMPLEX_TO_SCALAR returns the scalar for each mode: the real or imaginary
component, or the magnitude for the other modes (the phase modes included).

COMPLEX_COLORMAP_INPUT returns the input to be given to the applyColormap
(normalized to [0, 1]) and an opacity factor.
Clim and gamma apply to a scalar, not the colormap input: basically, phase modes
apply clim and gamma to the magnitude (and the phase is always mapped from its
full (-pi, pi] range) while other modes use real/imag component as appropriate.
"""

import numpy as np

from .shaders import Function

COMPLEX_MODE_IDS = {
    "real": 0,
    "imaginary": 1,
    "magnitude": 2,
    "phase": 3,
    "phase_magnitude": 4,
}
PHASE_MODES = ("phase", "phase_magnitude")

# note that glsl braces are doubled so they survive str.format

COMPLEX_TO_SCALAR = """
float complex_to_scalar(vec4 raw) {{
    if ($mode == {real}) return raw.r;
    if ($mode == {imaginary}) return raw.g;
    // magnitude, and the phase modes
    return length(raw.rg);
}}
""".format(**COMPLEX_MODE_IDS)

# signature: vec2 f(vec4 raw, vec2 clim, float gamma) -> (colormap input, opacity)
# $to_scalar must be set to a COMPLEX_TO_SCALAR function, see complex_functions
COMPLEX_COLORMAP_INPUT = """
vec2 complex_colormap_input(vec4 raw, vec2 clim, float gamma) {{
    // clim and gamma apply to the scalar (real, imag, or magnitude)
    float s = $to_scalar(raw);
    s = clamp(s, min(clim.x, clim.y), max(clim.x, clim.y));
    s = pow((s - clim.x) / (clim.y - clim.x), gamma);
    if ($mode != {phase} && $mode != {phase_magnitude})
        // no opacity regulator for non-phase modes
        return vec2(s, 1.0);

    // map phase from the whole (-pi, pi] range;
    // atan(0, 0) is undefined, so we map 0 -> 0 explicitly
    float phase = (raw.r == 0.0 && raw.g == 0.0) ? 0.0 : atan(raw.g, raw.r);
    float phase_norm = (phase + 3.14159265358979) / 6.28318530717959;
    // phase_magnitude uses the normalized magnitude as opacity
    return vec2(phase_norm, ($mode == {phase_magnitude}) ? s : 1.0);
}}
""".format(**COMPLEX_MODE_IDS)

def complex_functions(complex_mode):
    """Return the (to_scalar, colormap_input) GLSL Functions for a mode.

    colormap_input calls to_scalar. Use set_complex_functions_mode to switch
    mode without recompiling.
    """
    to_scalar = Function(COMPLEX_TO_SCALAR)
    colormap_input = Function(COMPLEX_COLORMAP_INPUT)
    colormap_input['to_scalar'] = to_scalar
    set_complex_functions_mode((to_scalar, colormap_input), complex_mode)
    return to_scalar, colormap_input


def set_complex_functions_mode(functions, complex_mode):
    """Update the $mode uniform of complex GLSL Functions."""
    for fn in functions:
        fn['mode'] = COMPLEX_MODE_IDS[complex_mode]


# CPU equivalent of the scalar for each mode (the one clim/gamma use)
CPU_COMPLEX_TO_SCALAR = {
    "real": np.real,
    "imaginary": np.imag,
    "magnitude": np.abs,
    "phase": np.abs,
    "phase_magnitude": np.abs,
}

def check_complex_mode(value):
    if value not in COMPLEX_MODE_IDS:
        raise ValueError(
            f'complex_mode must be one of {", ".join(sorted(COMPLEX_MODE_IDS))}, '
            f'not {value!r}'
        )


def default_complex_cmap(complex_mode, default):
    """Return the default colormap for a complex mode.

    The phase modes use the cyclic 'phase' colormap.
    """
    return 'phase' if complex_mode in PHASE_MODES else default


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
