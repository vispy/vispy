from vispy.scene.visuals import ComplexImage
from vispy.color import get_colormap
from vispy.visuals._complex import CPU_COMPLEX_TO_SCALAR
from vispy.testing import requires_application, requires_pyopengl, TestingCanvas
from vispy.testing.image_tester import downsample

import numpy as np
import pytest

from vispy.testing.rendered_array_tester import compare_render


def _expected(data, complex_mode):
    """CPU rendering of the image with a grays colormap and auto clims."""
    if not np.iscomplexobj(data):
        exp = data.copy()
    elif complex_mode in ("phase", "phase_magnitude"):
        # phase is always mapped from its full (-pi, pi] range
        return (np.angle(data) + np.pi) / (2 * np.pi)
    else:
        exp = CPU_COMPLEX_TO_SCALAR[complex_mode](data)
    exp -= exp.min()
    exp /= exp.max()
    return exp


# we add the np.float32 case to test that ComplexImage falls back to Image behavior
# if the data is not complex
@requires_application()
@pytest.mark.parametrize("input_dtype", [np.complex64, np.complex128, np.float32])
@pytest.mark.parametrize("complex_mode", ["magnitude", "real", "imaginary", "phase"])
def test_image_complex(input_dtype, complex_mode):
    """Test rendering of complex-valued image data."""
    shape = (40, 40)
    np.random.seed(0)
    data = np.random.random(shape).astype(input_dtype)
    if np.iscomplexobj(data):
        data.imag = np.random.random(shape) - 0.5

    with TestingCanvas(size=shape, bgcolor="w") as c:
        ComplexImage(data, cmap="grays", complex_mode=complex_mode, parent=c.scene)
        # render to canvas
        rendered = c.render()
        shape_ratio = rendered.shape[0] // data.shape[0]
        rendered = downsample(rendered, shape_ratio, axis=(0, 1))

        compare_render(_expected(data, complex_mode), rendered)


@requires_application()
def test_image_complex_phase_magnitude():
    """phase_magnitude colors by phase and uses the magnitude as opacity."""
    shape = (40, 40)
    rng = np.random.default_rng(0)
    data = (rng.uniform(0.1, 1, shape) * np.exp(1j * rng.uniform(-np.pi, np.pi, shape))).astype(np.complex64)

    with TestingCanvas(size=shape, bgcolor="k") as c:
        ComplexImage(data, cmap="grays", complex_mode="phase_magnitude", parent=c.scene)
        rendered = c.render()
        rendered = downsample(rendered, rendered.shape[0] // shape[0], axis=(0, 1)).astype(float)

    mag = np.abs(data)
    alpha = (mag - mag.min()) / (mag.max() - mag.min())
    expected = _expected(data, "phase_magnitude") * alpha
    # blended onto a black background
    np.testing.assert_allclose(rendered[..., :3], np.repeat(expected[..., None] * 255, 3, -1),
                               atol=2)


@requires_pyopengl()
def test_image_complex_clim():
    rng = np.random.default_rng(0)
    data = (rng.random((10, 10)) + 1j * (rng.random((10, 10)) - 0.5)).astype(np.complex64)
    mag = np.abs(data)

    im = ComplexImage(data, complex_mode="magnitude")
    assert im.clim == pytest.approx((mag.min(), mag.max()))

    # mode changes recompute the clims for the new scalar
    im.complex_mode = "real"
    assert im.clim == pytest.approx((data.real.min(), data.real.max()))
    # the phase modes apply clim to the magnitude
    im.complex_mode = "phase"
    assert im.clim == pytest.approx((mag.min(), mag.max()))

    # 'auto' clims follow new data
    im.set_data(data * 2)
    assert im.clim == pytest.approx((2 * mag.min(), 2 * mag.max()))
    # fixed clims are kept, across new data and mode changes
    im.clim = (0, 1)
    im.set_data(data * 3)
    assert im.clim == (0, 1)
    im.complex_mode = "imaginary"
    assert im.clim == (0, 1)
    # until 'auto' is set again
    im.clim = "auto"
    assert im.clim == pytest.approx((3 * data.imag.min(), 3 * data.imag.max()))

    with pytest.raises(ValueError):
        im.complex_mode = "foo"
    with pytest.raises(ValueError):
        ComplexImage(data, complex_mode="foo")

    # phase modes default to a cyclic colormap
    phase_cmap = get_colormap("phase")
    assert ComplexImage(data, complex_mode="phase").cmap is phase_cmap
    assert ComplexImage(data, complex_mode="magnitude").cmap is not phase_cmap


@requires_application()
def test_image_complex_set_data_switch():
    """Switching between complex and real data keeps rendering correctly."""
    shape = (40, 40)
    rng = np.random.default_rng(0)
    data = (rng.random(shape) + 1j * rng.random(shape)).astype(np.complex64)
    real = rng.random(shape).astype(np.float32)

    with TestingCanvas(size=shape, bgcolor="w") as c:
        im = ComplexImage(data, cmap="grays", complex_mode="magnitude", parent=c.scene)
        c.render()

        im.set_data(real)
        assert im.complex_mode is False
        rendered = c.render()
        rendered = downsample(rendered, rendered.shape[0] // shape[0], axis=(0, 1))
        compare_render(_expected(real, "magnitude"), rendered)

        im.set_data(data)
        assert im.complex_mode == "magnitude"
        rendered = c.render()
        rendered = downsample(rendered, rendered.shape[0] // shape[0], axis=(0, 1))
        compare_render(_expected(data, "magnitude"), rendered)


@requires_application()
def test_image_complex_mode_switch_render():
    """Switching complex_mode only updates a uniform; the render must follow."""
    shape = (40, 40)
    rng = np.random.default_rng(0)
    data = (rng.random(shape) + 1j * (rng.random(shape) - 0.5)).astype(np.complex64)

    with TestingCanvas(size=shape, bgcolor="w") as c:
        im = ComplexImage(data, cmap="grays", complex_mode="magnitude", parent=c.scene)
        for mode in ["magnitude", "real", "phase", "imaginary"]:
            im.complex_mode = mode
            im.cmap = "grays"
            rendered = c.render()
            rendered = downsample(rendered, rendered.shape[0] // shape[0], axis=(0, 1))
            compare_render(_expected(data, mode), rendered)
