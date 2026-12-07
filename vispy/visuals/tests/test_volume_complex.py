# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.

import numpy as np
import pytest

from vispy import scene
from vispy.testing import TestingCanvas, requires_application, requires_pyopengl
from vispy.testing.image_tester import downsample
from vispy.testing.rendered_array_tester import compare_render
from vispy.color import get_colormap
from vispy.visuals._complex import CPU_COMPLEX_TO_SCALAR

MODES = ["real", "imaginary", "magnitude", "phase", "phase_magnitude"]
METHODS = ["mip", "minip", "attenuated_mip", "translucent", "additive", "iso", "average"]


def _complex_data(shape=(20, 20, 20), seed=0):
    rng = np.random.default_rng(seed)
    magnitude = rng.uniform(0.1, 1.0, shape)
    phase = rng.uniform(-np.pi, np.pi, shape)
    return (magnitude * np.exp(1j * phase)).astype(np.complex64)


def _mip_view(c, size):
    v = c.central_widget.add_view(border_width=0)
    v.camera = 'arcball'
    v.camera.fov = 0
    v.camera.scale_factor = float(size)
    v.camera.center = ((size - 1) / 2,) * 3
    return v


@requires_pyopengl()
def test_complex_volume_defaults():
    data = _complex_data()
    V = scene.visuals.ComplexVolume(data, complex_mode='magnitude')
    mag = np.abs(data)
    assert V.clim == pytest.approx((mag.min(), mag.max()))
    # the threshold is computed on the magnitude, not on the real/imag view
    assert V.threshold == pytest.approx(mag.mean())

    # real/imaginary use their own scalar
    V.complex_mode = 'real'
    assert V.clim == pytest.approx((data.real.min(), data.real.max()))
    assert V.threshold == pytest.approx(data.real.mean())

    # the phase modes select by magnitude, so clim and threshold apply to it
    V.complex_mode = 'phase'
    assert V.clim == pytest.approx((mag.min(), mag.max()))
    assert V.threshold == pytest.approx(mag.mean())

    # a user threshold is kept across mode changes
    V.threshold = 0.5
    V.complex_mode = 'imaginary'
    assert V.threshold == 0.5

    with pytest.raises(ValueError):
        V.complex_mode = 'foo'
    with pytest.raises(ValueError):
        scene.visuals.ComplexVolume(data, complex_mode='foo')

    # phase modes default to a cyclic colormap
    V = scene.visuals.ComplexVolume(data, complex_mode='phase')
    phase_cmap = get_colormap('phase')
    assert V.cmap is phase_cmap
    np.testing.assert_allclose(phase_cmap.map(np.array([0.0])),
                               phase_cmap.map(np.array([1.0])))


@requires_pyopengl()
def test_complex_volume_set_data():
    data = _complex_data()
    V = scene.visuals.ComplexVolume(data)
    assert V.complex_mode == 'magnitude'

    # real data falls back to Volume behavior
    real = np.abs(data).astype(np.float32)
    V.set_data(real, clim='auto')
    assert V.complex_mode is False
    # 2-channel real data is not mistaken for complex data
    with pytest.raises(ValueError):
        V.set_data(np.zeros((20, 20, 20, 2), np.float32))

    V.set_data(data * 2, clim='auto')
    assert V.complex_mode == 'magnitude'
    assert V.clim == pytest.approx((2 * np.abs(data).min(), 2 * np.abs(data).max()))
    # 'auto' clims follow new data, even without passing clim again
    V.set_data(data * 3)
    assert V.clim == pytest.approx((3 * np.abs(data).min(), 3 * np.abs(data).max()))

    # fixed clims are kept, across new data and mode changes
    V.clim = (0, 1)
    V.set_data(data * 4)
    assert V.clim == (0, 1)
    V.complex_mode = 'real'
    assert V.clim == (0, 1)
    # until 'auto' is set again
    V.clim = 'auto'
    assert V.clim == pytest.approx((4 * data.real.min(), 4 * data.real.max()))

    with pytest.raises(ValueError):
        V.set_data(np.zeros((20, 20), np.complex64))


@requires_pyopengl()
@requires_application()
@pytest.mark.parametrize('method', METHODS)
@pytest.mark.parametrize('complex_mode', MODES)
def test_complex_volume_draw(complex_mode, method):
    """All mode/method combinations compile and draw."""
    data = _complex_data()
    with TestingCanvas(size=(40, 40), bgcolor='k') as c:
        v = _mip_view(c, data.shape[0])
        scene.visuals.ComplexVolume(data, complex_mode=complex_mode, method=method,
                                    parent=v.scene)
        c.render()


@requires_pyopengl()
@requires_application()
@pytest.mark.parametrize('complex_mode', ['real', 'imaginary', 'magnitude'])
def test_complex_volume_mip_scalar(complex_mode):
    data = _complex_data()
    size = data.shape[0]
    with TestingCanvas(size=(size, size), bgcolor='k') as c:
        v = _mip_view(c, size)
        scene.visuals.ComplexVolume(data, complex_mode=complex_mode, cmap='grays',
                                    interpolation='nearest', parent=v.scene)
        rendered = c.render()
        rendered = downsample(rendered, rendered.shape[0] // size, axis=(0, 1)).astype(rendered.dtype)

        scalar = CPU_COMPLEX_TO_SCALAR[complex_mode](data)
        scalar = (scalar - scalar.min()) / (scalar.max() - scalar.min())
        compare_render(scalar.max(axis=1), rendered)


@requires_pyopengl()
@requires_application()
@pytest.mark.parametrize('complex_mode', ['phase', 'phase_magnitude'])
def test_complex_volume_mip_phase(complex_mode):
    """MIP in phase modes shows the phase of the voxel with the highest magnitude."""
    data = _complex_data()
    size = data.shape[0]
    with TestingCanvas(size=(size, size), bgcolor='k') as c:
        v = _mip_view(c, size)
        scene.visuals.ComplexVolume(data, complex_mode=complex_mode, cmap='grays',
                                    interpolation='nearest', parent=v.scene)
        rendered = c.render()
        rendered = downsample(rendered, rendered.shape[0] // size, axis=(0, 1)).astype(float)

    mag = np.abs(data)
    idx = np.expand_dims(mag.argmax(axis=1), 1)
    selected = np.take_along_axis(data, idx, axis=1)[:, 0]
    expected = (np.angle(selected) + np.pi) / (2 * np.pi)
    if complex_mode == 'phase_magnitude':
        sel_mag = np.abs(selected)
        expected = expected * (sel_mag - mag.min()) / (mag.max() - mag.min())
    np.testing.assert_allclose(rendered[..., :3], np.repeat(expected[..., None] * 255, 3, -1),
                               atol=2)


@requires_pyopengl()
@requires_application()
def test_complex_volume_mode_switch_render():
    """Switching complex_mode only updates a uniform; the render must follow."""
    data = _complex_data()
    size = data.shape[0]
    with TestingCanvas(size=(size, size), bgcolor='k') as c:
        v = _mip_view(c, size)
        volume = scene.visuals.ComplexVolume(data, complex_mode='magnitude', cmap='grays',
                                             interpolation='nearest', parent=v.scene)
        c.render()
        for mode in ['real', 'imaginary', 'magnitude']:
            volume.complex_mode = mode
            rendered = c.render()
            rendered = downsample(rendered, rendered.shape[0] // size, axis=(0, 1)).astype(rendered.dtype)
            scalar = CPU_COMPLEX_TO_SCALAR[mode](data)
            scalar = (scalar - scalar.min()) / (scalar.max() - scalar.min())
            compare_render(scalar.max(axis=1), rendered)
