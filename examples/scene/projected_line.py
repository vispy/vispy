# -*- coding: utf-8 -*-
# vispy: gallery 2
# -----------------------------------------------------------------------------
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.
# -----------------------------------------------------------------------------
"""
Projected Lines in 3D
=====================

Thick lines extruded in screen space, so they keep a constant width in
pixels at any depth (or scale with the scene, like tubes), and are depth
tested against the rest of the scene: here, a sphere that the line passes
behind.

Scenes (the running frame rate is printed to the console):

* 1: a spinning closed loop on a saddle, with a color gradient
* 2: three straight segments with butt, square and round caps, viewed
  orthographically; press "e" to look straight down them (end-on, a
  butt-capped segment has no area, a square-capped one is a square and a
  round-capped one a disc)

Keys:

* 1 / 2: switch scene
* up / down: more / fewer points
* right / left: more / less noise
* + / -: wider / narrower lines
* a: antialiasing on / off
* t: translucent / opaque lines
* j: cycle joins (miter, round, bevel)
* s: width in screen pixels / in scene units (within 1-50 px)
* space: pause / resume spinning
* e: end-on view (scene 2)
* r: reset the view
"""
import sys

import numpy as np

from vispy import app, scene
from vispy.color import get_colormap
from vispy.gloo.gl import use_gl
from vispy.visuals.transforms import MatrixTransform, STTransform

try:
    use_gl('gl+')  # lets the lines draw with instancing
except Exception:
    pass

POINTS = [100, 300, 1_000, 3_000, 10_000, 30_000, 100_000, 300_000,
          1_000_000, 3_000_000]
NOISE = [0, 0.003, 0.01, 0.03, 0.1, 0.3]  # in scene units
JOINS = ['miter', 'round', 'bevel']
CAPS = ['butt', 'square', 'round']

state = dict(scene=1, points=2, noise=0, spin=True, angle=0.0, alpha=1.0)

canvas = scene.SceneCanvas(keys='interactive', size=(800, 600), show=True)
view = canvas.central_widget.add_view()
view.camera = scene.TurntableCamera(fov=45)
# The default depth range (1e6) is far too deep for this small scene when
# orthographic: the floor of scene 2 would z-fight with the segments.
view.camera.depth_value = 1000

# The loop of scene 1, spun about the z axis by its transform.
line = scene.visuals.ProjectedLine(width=4, parent=view.scene)
line.transform = MatrixTransform()

# An opaque sphere for the loop to pass behind. Opaque things should be
# drawn first (lower order draws first): translucent lines don't write
# depth, so anything drawn after them would cover them, and antialiased
# edges blend with what is already drawn.
sphere = scene.visuals.Sphere(radius=2.5, rows=40, cols=40, shading='smooth',
                              color=(0.6, 0.6, 0.65, 1), parent=view.scene)
sphere.order = -1

# Scene 2: single segments along z with each cap style.
caps_scene = scene.Node(parent=view.scene)
cap_lines = []
for i, (caps, color) in enumerate(zip(CAPS, ['#ff0', '#0ff', '#f0f'])):
    x = 4 * (i - 1)
    cap_lines.append(scene.visuals.ProjectedLine(
        pos=np.array([[x, 0, 0], [x, 0, 6]], np.float32), color=color,
        width=20, caps=caps, parent=caps_scene))
    scene.visuals.Text(caps, pos=(x, -2, 0), color=color, font_size=10,
                       parent=caps_scene)
# A grid floor and axes to show the orientation of the segments.
floor = scene.visuals.Plane(16, 10, 16, 10, color=(0.2, 0.2, 0.25, 1),
                            edge_color=(0.45, 0.45, 0.5, 1), parent=caps_scene)
floor.transform = STTransform(translate=(0, 1, -0.1))
floor.order = -1
axis = scene.visuals.XYZAxis(width=2, parent=caps_scene)
axis.transform = STTransform(scale=(2, 2, 2), translate=(-7, -3, 0))
all_lines = [line] + cap_lines


def make_points():
    """The positions and colors of the loop of scene 1."""
    n = POINTS[state['points']]
    rng = np.random.default_rng(0)
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    pos = np.column_stack([4 * np.cos(t), 4 * np.sin(t),
                           1.5 * np.cos(2 * t)])
    pos = pos + rng.normal(0, NOISE[state['noise']], pos.shape)
    color = get_colormap('hsl').map(t / (2 * np.pi))
    color[:, 3] = state['alpha']
    # repeat the first point to close the loop
    pos = np.vstack([pos, pos[:1]])
    color = np.vstack([color, color[:1]])
    return pos.astype(np.float32), color


def status():
    if state['scene'] == 2:
        data = 'caps scene'
    else:
        data = '%s points, noise %s' % (format(POINTS[state['points']], ','),
                                        NOISE[state['noise']])
    return ('%s | width %.3g %s | join %s | antialias %s | %s | %s'
            % (data, line.width,
               'px' if line.scaling == 'fixed' else 'units',
               line.join, 'on' if line.antialias else 'off',
               'opaque' if state['alpha'] == 1 else 'translucent',
               line._method))


def report():
    canvas.title = 'Projected lines: ' + status()
    print(status())


def reset_view():
    # the caps scene is orthographic, so the segments are parallel on screen
    view.camera.fov = 0 if state['scene'] == 2 else 45
    view.camera.elevation = 30
    view.camera.azimuth = 30
    if state['scene'] == 2:
        view.camera.center = (0, 0, 3)
        view.camera.scale_factor = 16
    else:
        view.camera.set_range()


def set_scene(number):
    state['scene'] = number
    line.visible = sphere.visible = number == 1
    caps_scene.visible = number == 2
    reset_view()
    report()


@canvas.events.key_press.connect
def on_key_press(event):
    key = event.key.name if event.key is not None else None
    if event.text in ('1', '2'):
        set_scene(int(event.text))
        return
    elif key in ('Up', 'Down', 'Left', 'Right'):
        if state['scene'] == 2:
            return
        name, levels = (('points', POINTS) if key in ('Up', 'Down')
                        else ('noise', NOISE))
        step = 1 if key in ('Up', 'Right') else -1
        state[name] = int(np.clip(state[name] + step, 0, len(levels) - 1))
        pos, color = make_points()
        line.set_data(pos=pos, color=color)
    elif event.text in ('+', '=', '-'):
        factor = 1.25 if event.text != '-' else 1 / 1.25
        for ln in all_lines:
            ln.width = ln.width * factor
    elif event.text == 'a':
        antialias = 0 if line.antialias else 1
        for ln in all_lines:
            ln.antialias = antialias
    elif event.text == 't':
        state['alpha'] = 0.5 if state['alpha'] == 1 else 1.0
        for ln in all_lines:
            color = ln.color.copy()
            color[:, 3] = state['alpha']
            ln.set_data(color=color)
    elif event.text == 'j':
        join = JOINS[(JOINS.index(line.join) + 1) % len(JOINS)]
        for ln in all_lines:
            ln.join = join
    elif event.text == 's':
        # scene units per pixel at the center of the view, to keep about the
        # same widths
        k = view.camera.scale_factor / canvas.size[1]
        scaled = line.scaling == 'fixed'
        for ln in all_lines:
            ln.scaling = 'scene' if scaled else 'fixed'
            ln.canvas_width_limits = (1, 50) if scaled else None
            ln.width = ln.width * k if scaled else ln.width / k
    elif event.text == ' ':
        state['spin'] = not state['spin']
    elif event.text == 'e' and state['scene'] == 2:
        # look straight down the segments (all exactly end-on, since the
        # view is orthographic)
        view.camera.elevation = 90
        view.camera.azimuth = 0
        view.camera.center = (0, 0, 3)
        return
    elif event.text == 'r':
        reset_view()
        return
    else:
        return
    report()


def on_timer(event):
    if state['spin']:
        state['angle'] += 20 * event.dt  # degrees per second
        line.transform.reset()
        line.transform.rotate(state['angle'], (0, 0, 1))
    canvas.update()  # keep drawing so that the frame rate is measured


print(__doc__)
timer = app.Timer('auto', connect=on_timer, start=True)
canvas.measure_fps()
line.set_data(*make_points())
set_scene(1)

if __name__ == '__main__' and sys.flags.interactive == 0:
    canvas.app.run()
