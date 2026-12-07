# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.

import numpy as np

from ._complex import (COMPLEX_COLORMAP_INPUT, COMPLEX_MODE_IDS,
                       check_complex_mode, complex_clim, complex_scalar,
                       convert_complex_to_float_view, default_complex_cmap)
from .shaders import Function
from .volume import VolumeVisual

# The complex modes map onto the VolumeVisual shader hooks with GLSL functions
# shared by all modes, selecting the mode with their $mode uniform (see ._complex):
#   * $colormapInput: COMPLEX_COLORMAP_INPUT, shared with ComplexImage.
#   * $toScalar: the scalar used by the ray sampling comparisons (mip and
#     similar, iso threshold, gradients). The phase modes use the magnitude:
#     the strongest voxel wins and is then colored by its phase, isosurfaces are
#     magnitude isosurfaces, and gradients never deal with the phase wraparound.
#   * $averageSample: the value accumulated by the 'average' method. Magnitude
#     accumulates abs(z), giving mean(abs(z)); the other modes accumulate the
#     complex values, which is linear for real/imaginary and a magnitude-weighted
#     circular mean for the phase modes.
# GLSL braces are doubled, since the mode ids are substituted with str.format.

_COMPLEX_TO_SCALAR = """
float complex_to_scalar(vec4 c) {{
    if ($mode == {real}) return c.r;
    if ($mode == {imaginary}) return c.g;
    // magnitude, and the phase modes, which select samples by magnitude
    return length(c.rg);
}}
""".format(**COMPLEX_MODE_IDS)

_COMPLEX_AVERAGE_SAMPLE = """
vec4 complex_average_sample(vec4 c) {{
    // storing abs(z) in the real channel keeps length(c.rg) == abs(z), so the
    // other functions need no special casing
    if ($mode == {magnitude}) return vec4(length(c.rg), 0.0, 0.0, c.a);
    return c;
}}
""".format(**COMPLEX_MODE_IDS)


class ComplexVolumeVisual(VolumeVisual):
    """:class:`~vispy.visuals.VolumeVisual` subclass displaying a complex-valued volume.

    This class handles complex values by using an rg32f float texture behind the scenes,
    storing the real component in the "r" value and the imaginary in the "g" value.

    Parameters
    ----------
    vol : ndarray
        Complex valued volume data. Should be a three dimensional array with a dtype
        of np.complex64 or np.complex128. Real data is also accepted, in which case
        the visual behaves like a :class:`~vispy.visuals.VolumeVisual`.
    complex_mode : str
        How complex values are rendered:

            * 'real': show only the real component.
            * 'imaginary': show only the imaginary component.
            * 'magnitude': show the magnitude (`np.abs`) of the complex value.
            * 'phase': color by the phase (`np.angle`) of the complex value.
            * 'phase_magnitude': color by the phase, and use the magnitude as opacity.

        In the 'phase' and 'phase_magnitude' modes, rendering methods select
        samples by their magnitude (e.g. 'mip' shows the phase of the strongest
        voxel along the ray, 'iso' draws a magnitude isosurface colored by
        phase), ``clim``, ``gamma`` and ``threshold`` apply to the magnitude,
        and the phase is always mapped from its full (-pi, pi] range onto the
        colormap. A cyclic colormap (such as 'phase', or matplotlib's
        'twilight') should be used for these modes.

        The 'average' method averages the magnitude (mean(abs(z))) in
        'magnitude' mode, and the complex values in the other modes, which
        is a magnitude-weighted circular mean for the phase modes.
    cmap : str | Colormap | None
        Colormap to use. If None (default), the cyclic 'phase' colormap is used
        for the phase modes, and 'grays' otherwise.
    **kwargs : dict
        Keyword arguments to pass to :class:`~vispy.visuals.VolumeVisual`.
    """

    COMPLEX_MODES = frozenset(COMPLEX_MODE_IDS)

    def __init__(self, vol, complex_mode="magnitude", cmap=None, **kwargs):
        check_complex_mode(complex_mode)
        self._complex_mode = complex_mode
        vol = np.asarray(vol)
        self._data_is_complex = np.iscomplexobj(vol)
        self._data = vol if self._data_is_complex else None
        # the same shader functions serve all complex modes: switching mode only
        # updates their $mode uniform, without recompiling the shader
        self._complex_hooks = {
            'toScalar': Function(_COMPLEX_TO_SCALAR),
            'colormapInput': Function(COMPLEX_COLORMAP_INPUT),
            'averageSample': Function(_COMPLEX_AVERAGE_SAMPLE),
        }
        self._update_complex_hooks_mode()

        if cmap is None:
            cmap = default_complex_cmap(complex_mode, 'grays')

        auto_threshold = kwargs.get("threshold") is None
        if self._data_is_complex:
            # complex data needs a float texture, and 'auto' allows switching
            # between complex (rg32f) and real (r32f) data in set_data
            kwargs["texture_format"] = "auto"
            if auto_threshold:
                kwargs["threshold"] = self._calc_complex_threshold()

        super().__init__(vol, cmap=cmap, **kwargs)
        # set after super().__init__, since that goes through the threshold setter
        self._auto_threshold = auto_threshold and self._data_is_complex

    def _create_texture(self, texture_format, data, **texture_kwargs):
        if np.iscomplexobj(data):
            texture_kwargs["format"] = "rg"
            data = convert_complex_to_float_view(data)
        return super()._create_texture(texture_format, data, **texture_kwargs)

    def _check_volume_shape(self, vol):
        if self._data_is_complex:
            # complex data was converted to a (z, y, x, 2) float view
            if not (vol.ndim == 4 and vol.shape[-1] == 2):
                raise ValueError(
                    f'ComplexVolume visual needs a 3D complex array. Got {vol.shape[:-1]}.'
                )
            return
        super()._check_volume_shape(vol)

    def set_data(self, vol, clim=None, copy=True):
        """Set the volume data.

        Parameters
        ----------
        vol : ndarray
            The 3D volume. Can be complex or real.
        clim : tuple | str | None
            Colormap limits to use (min, max), or 'auto'. None keeps the
            current limits.
        copy : bool
            See :meth:`VolumeVisual.set_data`.
        """
        vol = np.asarray(vol)
        is_complex = np.iscomplexobj(vol)
        if is_complex != self._data_is_complex:
            # the shader hooks depend on whether the data is complex
            self._need_interpolation_update = True
        self._data_is_complex = is_complex

        if is_complex:
            if vol.ndim != 3:
                raise ValueError(
                    f'ComplexVolume visual needs a 3D complex array. Got {vol.shape}.'
                )
            self._data = vol
            # FUTURE: Add formal way of defining texture format from set_data
            self._texture._format = "rg"
            if isinstance(clim, str) and clim == "auto":
                clim = self._calc_complex_clim()
            vol = convert_complex_to_float_view(vol)
        else:
            self._data = None
            self._texture._format = None
        return super().set_data(vol, clim=clim, copy=copy)

    @property
    def complex_mode(self):
        """The complex mode, or False if the data is not complex."""
        return self._data_is_complex and self._complex_mode

    @complex_mode.setter
    def complex_mode(self, value):
        check_complex_mode(value)
        if self._complex_mode != value:
            self._complex_mode = value
            if self._data_is_complex:
                self.clim = "auto"
                if self._auto_threshold:
                    VolumeVisual.threshold.fset(self, self._calc_complex_threshold())
            self._update_complex_hooks_mode()
            self.update()

    def _update_complex_hooks_mode(self):
        for fn in self._complex_hooks.values():
            fn['mode'] = COMPLEX_MODE_IDS[self._complex_mode]

    @property
    def threshold(self):
        """The threshold value to apply for the isosurface render method.

        For complex data, it applies to the same scalar as ``clim``: the
        real or imaginary component, or the magnitude for the other modes.
        """
        return VolumeVisual.threshold.fget(self)

    @threshold.setter
    def threshold(self, value):
        self._auto_threshold = False
        VolumeVisual.threshold.fset(self, value)

    @property
    def _to_scalar_snippet(self):
        if self._data_is_complex:
            return self._complex_hooks['toScalar']
        return super()._to_scalar_snippet

    @property
    def _colormap_input_snippet(self):
        if self._data_is_complex:
            return self._complex_hooks['colormapInput']
        return super()._colormap_input_snippet

    @property
    def _average_sample_snippet(self):
        if self._data_is_complex:
            return self._complex_hooks['averageSample']
        return super()._average_sample_snippet

    @VolumeVisual.clim.setter
    def clim(self, value):
        if isinstance(value, str) and value == "auto" and self._data_is_complex:
            value = self._calc_complex_clim()
        VolumeVisual.clim.fset(self, value)

    def _calc_complex_clim(self):
        # it would be nice if this could be done in the scalable texture mixin,
        # but that would require the mixin knowing about the complex mode.
        return complex_clim(self._data, self._complex_mode)

    def _calc_complex_threshold(self):
        return float(complex_scalar(self._data, self._complex_mode).mean())
