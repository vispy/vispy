# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.
"""Tests for ProjectedLineVisual."""

import numpy as np
import pytest

from vispy import scene
from vispy.testing import (requires_application, TestingCanvas,
                           run_tests_if_main)
from vispy.visuals import ProjectedLineVisual

HOOK = np.array([[0, 0, 0], [10, 0, 0], [10, 10, 10], [11, 0, 0],
                 [0, 10, 5]], dtype=np.float32)


def test_invalid_options():
    for kwargs in [dict(join='arcs'), dict(caps='arrow'),
                   dict(miter_limit=0.5), dict(scaling='visual'),
                   dict(canvas_width_limits=(5, 2)), dict(method='points'),
                   dict(pos=np.zeros((3, 4)))]:
        with pytest.raises(ValueError):
            ProjectedLineVisual(**{'pos': HOOK, **kwargs})


def _line_canvas(pos, camera=None, **kwargs):
    c = TestingCanvas(size=(100, 100), bgcolor='black')
    view = c.central_widget.add_view()
    view.camera = camera or scene.PanZoomCamera(rect=(0, 0, 100, 100))
    line = scene.visuals.ProjectedLine(pos=pos, parent=view.scene, **kwargs)
    return c, line


def _render(c):
    """The red channel above half, and the canvas' pixel scale."""
    img = c.render()
    return img[..., 0] > 128, img.shape[1] / c.size[0]


@requires_application()
@pytest.mark.parametrize('caps, extension', [
    ('butt', 0), ('square', 5), ('round', 5)])
def test_width_and_caps(rendering_method, caps, extension):
    # two separate segments, each capped at both ends
    pos = np.array([[20, 30], [80, 30], [20, 70], [80, 70]], np.float32)
    c, _ = _line_canvas(pos, color='white', width=10, caps=caps,
                        connect='segments')
    with c:
        mask, s = _render(c)
    assert abs(mask[:, int(50 * s)].sum() / s - 2 * 10) <= 2
    for y in (30, 70):
        assert abs(mask[int(y * s)].sum() / s - (60 + 2 * extension)) <= 1.5


@requires_application()
def test_width_with_perspective_and_scaling(rendering_method):
    # a line receding into the distance keeps its width in pixels...
    pos = np.array([[0, 0, 0], [0, 40, 0]], np.float32)
    cam = scene.TurntableCamera(fov=60, elevation=10, azimuth=0,
                                center=(0, 20, 0), distance=25)
    c, line = _line_canvas(pos, camera=cam, color='white', width=6)
    with c:
        mask, s = _render(c)
        widths = mask.sum(axis=1)[mask.any(axis=1)] / s
        np.testing.assert_allclose(widths[3:-3], 6, atol=1.01)
        # ...or with scaling='scene', narrows with distance like a tube
        line.scaling = 'scene'
        line.width = 1
        mask, s = _render(c)
        widths = mask.sum(axis=1)[mask.any(axis=1)]
        assert widths[3] < widths[-4] / 2


@requires_application()
def test_scaling_with_zoom(rendering_method):
    pos = np.array([[10, 50], [90, 50]], np.float32)
    for limits, expected in [(None, 12), ((None, 8), 8)]:
        c, _ = _line_canvas(pos, camera=scene.PanZoomCamera(
            rect=(25, 25, 50, 50)), color='white', width=6, scaling='scene',
            canvas_width_limits=limits)
        with c:
            mask, s = _render(c)
        assert abs(mask[:, int(50 * s)].sum() / s - expected) <= 1


@requires_application()
@pytest.mark.parametrize('join', ['miter', 'round', 'bevel'])
def test_translucent_joins_do_not_overlap(rendering_method, join):
    # half-transparent white over black: anywhere the line overlapped itself
    # would be blended twice, and brighter (~191 instead of ~128)
    zigzag = [[10, 20], [90, 30], [15, 45], [85, 60], [30, 85]]
    # a closed loop is joined at its seam too (rather than capped twice)
    square = [[20, 20], [80, 20], [80, 80], [20, 80], [20, 20]]
    for pos in (zigzag, square):
        c, _ = _line_canvas(np.array(pos, np.float32),
                            color=(1, 1, 1, 0.5), width=10, join=join)
        with c:
            red = c.render()[..., 0]
        assert 120 <= red.max() <= 131


@requires_application()
def test_depth_writes(monkeypatch):
    """Opaque lines write depth, translucent ones don't, and the depth mask
    is restored afterwards (otherwise the next frame's glClear would not
    clear the depth buffer)."""
    from vispy.gloo import gl
    from vispy.visuals.visual import Visual
    pos = np.array([[10, 50], [90, 50]], np.float32)
    c, line = _line_canvas(pos, width=4)
    draw = Visual.draw
    masks = []

    def record(self):
        if self is line:
            masks.append(self._vshare.gl_state['depth_mask'])
        draw(self)
    monkeypatch.setattr(Visual, 'draw', record)
    with c:
        for color, antialias, passes in [((1, 0, 0, 0.5), 1, [False]),
                                         ('red', 0, [True]),
                                         ('red', 1, [True, False])]:
            line.set_data(color=color)
            line.antialias = antialias
            masks.clear()
            c.render()
            assert masks == passes
            c.context.flush_commands()
            assert gl.glGetParameter(gl.GL_DEPTH_WRITEMASK)


@requires_application()
@pytest.mark.parametrize('pos, camera', [
    # camera inside the scene, some vertices behind it
    (HOOK, dict(distance=1, azimuth=20, elevation=10, center=(5, 5, 3))),
    # a join right in front of the camera whose previous point is behind it
    (np.array([[0.3, -50, -0.2], [0.3, 5, -0.2], [-2, 20, 1]], np.float32),
     dict(distance=1, azimuth=10, elevation=5, center=(0, 0, 0))),
])
def test_vertices_behind_camera(rendering_method, pos, camera):
    """The thick line covers the GL line, without spikes: its area stays
    close to (GL line length) x (width)."""
    width = 5
    masks = []
    for kind in ('gl', 'projected'):
        with TestingCanvas(size=(100, 100), bgcolor='black') as c:
            view = c.central_widget.add_view()
            view.camera = scene.TurntableCamera(fov=70, **camera)
            if kind == 'gl':
                scene.visuals.Line(pos=pos, color='white', method='gl',
                                   parent=view.scene)
            else:
                scene.visuals.ProjectedLine(pos=pos, color='white',
                                            width=width, parent=view.scene)
            mask, s = _render(c)
            masks.append(mask)
    gl, proj = masks
    assert gl.any() and not (gl & ~proj).any()
    assert proj.sum() <= (gl.sum() / s * 1.5 * width + 4 * width ** 2) * s ** 2


run_tests_if_main()
