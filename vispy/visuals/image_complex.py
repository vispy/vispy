# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.

import numpy as np

from ._complex import (COMPLEX_COLORMAP_INPUT, COMPLEX_MODE_IDS,
                       check_complex_mode, complex_clim,
                       convert_complex_to_float_view, default_complex_cmap)
from .image import ImageVisual, _IS_NAN_NEVER
from .shaders import Function

# Same hooks as ComplexVolumeVisual: $colormap_input returns the colormap input
# (x) and an opacity factor (y), see ._complex for how it handles each mode.
_COMPLEX_COLOR_TRANSFORM = """
vec4 complex_color_transform(vec4 c) {
    vec2 cmap_input = $colormap_input(c, $clim, $gamma);
    vec4 color = $cmap(cmap_input.x);
    color.a *= cmap_input.y;
    return color;
}
"""


class ComplexImageVisual(ImageVisual):
    """:class:`~vispy.visuals.ImageVisual` subclass displaying a complex-valued image.

    This class handles complex values by using an rg32f float texture behind the scenes,
    storing the real component in the "r" value and the imaginary in the "g" value.

    Parameters
    ----------
    data : ndarray
        Complex valued image data. Should be a two dimensional array with a dtype
        of np.complex64 or np.complex128. Real data is also accepted, in which case
        the visual behaves like an :class:`~vispy.visuals.ImageVisual`.
    complex_mode : str
        How complex values are rendered:

            * 'real': show only the real component.
            * 'imaginary': show only the imaginary component.
            * 'magnitude': show the magnitude (`np.abs`) of the complex value.
            * 'phase': color by the phase (`np.angle`) of the complex value.
            * 'phase_magnitude': color by the phase, and use the magnitude as opacity.

        In the 'phase' and 'phase_magnitude' modes, ``clim`` and ``gamma``
        apply to the magnitude, and the phase is always mapped from its full
        (-pi, pi] range onto the colormap. A cyclic colormap (such as 'phase',
        or matplotlib's 'twilight') should be used for these modes.
    cmap : str | Colormap | None
        Colormap to use. If None (default), the cyclic 'phase' colormap is used
        for the phase modes, and 'viridis' otherwise.
    clim : str | tuple
        Color limits, applied to the real or imaginary component, or to the
        magnitude for the other modes. 'auto' (default) uses the min and max
        of that scalar, and is recomputed when the data or the mode change.
    **kwargs : dict
        Keyword arguments to pass to :class:`~vispy.visuals.ImageVisual`.
    """

    COMPLEX_MODES = frozenset(COMPLEX_MODE_IDS)

    def __init__(self, data=None, complex_mode="magnitude", cmap=None, clim="auto", **kwargs):
        check_complex_mode(complex_mode)
        # all attributes must be defined before ImageVisual.__init__ freezes the visual
        self._complex_mode = complex_mode
        self._complex_data = None
        self._data_is_complex = False
        self._clim_is_auto = True
        # the same shader function serves all complex modes: switching mode only
        # updates its $mode uniform, without rebuilding the color transform
        self._colormap_input = Function(COMPLEX_COLORMAP_INPUT)
        self._colormap_input['mode'] = COMPLEX_MODE_IDS[complex_mode]
        if data is not None:
            data = np.asarray(data)
            if np.iscomplexobj(data):
                self._data_is_complex = True
                self._complex_data = data
        if self._data_is_complex or data is None:
            # complex data needs a float texture, and 'auto' allows switching
            # between complex (rg32f) and real (r32f) data in set_data
            kwargs["texture_format"] = "auto"

        if cmap is None:
            cmap = default_complex_cmap(complex_mode, 'viridis')
        super().__init__(data=data, cmap=cmap, clim=clim, **kwargs)

    def _init_texture(self, data, texture_format, **texture_kwargs):
        if data is not None and np.iscomplexobj(data):
            texture_kwargs["format"] = "rg"
            data = convert_complex_to_float_view(data)
        return super()._init_texture(data, texture_format, **texture_kwargs)

    def set_data(self, image, copy=False):
        """Set the image data.

        Parameters
        ----------
        image : array-like
            The image data. Can be complex or real.
        copy : bool
            Whether to copy the data before storing it.
        """
        data = np.asarray(image)
        is_complex = np.iscomplexobj(data)
        if is_complex != self._data_is_complex:
            self._need_colortransform_update = True
        self._data_is_complex = is_complex

        if is_complex:
            if copy:
                data = data.copy()
            self._complex_data = data
            # FUTURE: Add formal way of defining texture format from set_data
            self._texture._format = "rg"
            data = convert_complex_to_float_view(data)
        else:
            self._complex_data = None
            self._texture._format = None

        if self._clim_is_auto:
            # keep 'auto' clims in sync with the data, like ImageVisual does;
            # for complex data they are computed on the CPU from the mode's scalar
            self._texture.set_clim(
                complex_clim(self._complex_data, self._complex_mode) if is_complex else "auto"
            )
        return super().set_data(data, copy=copy)

    @property
    def complex_mode(self):
        """The complex mode, or False if the data is not complex."""
        return self._data_is_complex and self._complex_mode

    @complex_mode.setter
    def complex_mode(self, value):
        check_complex_mode(value)
        if self._complex_mode != value:
            self._complex_mode = value
            self._colormap_input['mode'] = COMPLEX_MODE_IDS[value]
            if self._data_is_complex:
                self.clim = "auto"
            self.update()

    @ImageVisual.clim.setter
    def clim(self, clim):
        self._clim_is_auto = isinstance(clim, str) and clim == "auto"
        if self._clim_is_auto and self._data_is_complex:
            # it would be nice if this could be done in the scalable texture mixin,
            # but that would require the mixin knowing about the complex mode.
            clim = complex_clim(self._complex_data, self._complex_mode)
        ImageVisual.clim.fset(self, clim)

    def _build_color_transform(self):
        if not self._data_is_complex:
            return super()._build_color_transform()
        fun = Function(_COMPLEX_COLOR_TRANSFORM)
        fun['colormap_input'] = self._colormap_input
        fun['cmap'] = Function(self.cmap.glsl_map)
        fun['clim'] = self._texture.clim_normalized
        fun['gamma'] = self.gamma
        self.shared_program.frag['is_nan'] = Function(_IS_NAN_NEVER)
        self.shared_program.frag['bad_color'] = self.cmap.bad_color.rgba
        return fun

    def _set_colortransform_param(self, name, value):
        if self._data_is_complex:
            self.shared_program.frag['color_transform'][name] = value
        else:
            super()._set_colortransform_param(name, value)
