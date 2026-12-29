# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.
import numpy as np
import pytest

from vispy.color import Colormap
from vispy.scene.visuals import Mesh
from vispy.testing import TestingCanvas, requires_application, run_tests_if_main
from vispy.visuals.filters import ZColormapFilter
from vispy.visuals.transforms import MatrixTransform


@requires_application()
@pytest.mark.parametrize("perspective", [False, True])
def test_z_colormap_filter(perspective):
    """Test that a mesh is colored by the z coordinate of its vertices."""
    # z goes from 0 at the left edge to 0.5 at the right edge
    vertices = np.array([[0, 0, 0], [100, 0, 0.5], [100, 100, 0.5], [0, 100, 0]], dtype=np.float32)
    faces = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.uint32)
    with TestingCanvas(size=(100, 100), bgcolor="k") as c:
        mesh = Mesh(vertices, faces, color="g", parent=c.scene)
        if perspective:
            # w = 1 - z, so the right edge is magnified
            matrix = np.eye(4)
            matrix[2, 3] = -1
            mesh.transform = MatrixTransform(matrix)
        mesh.attach(ZColormapFilter(Colormap(["r", "b"]), zrange=(0, 0.5)))
        row = c.render()[25, :, :3].astype(int)

    assert np.all(row[:, 1] == 0)
    np.testing.assert_allclose(row.sum(axis=1), 255, atol=2)
    np.testing.assert_allclose(row[0], (255, 0, 0), atol=5)
    # with perspective the edge at z = 0.5 is drawn at x = 200, and x = 100 shows z = 1/3
    np.testing.assert_allclose(row[-1, 2], 170 if perspective else 255, atol=5)


run_tests_if_main()
