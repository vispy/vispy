# -*- coding: utf-8 -*-
# Copyright (c) Vispy Development Team. All Rights Reserved.
# Distributed under the (new) BSD License. See LICENSE.txt for more info.
"""Screen-space projected (thick) lines for 2D and 3D scenes.

The technique follows the "projected lines" section of Matt DesLauriers'
"Drawing Lines is Hard" and the basic implementation in Idetik
(https://github.com/Biohub/idetik, MIT): every vertex carries the positions
of its neighbors, all three are projected to the screen, and the vertex is
extruded along the (mitered) screen-space normal so the line has a constant
width regardless of depth.

Supports two methods:
  * 'vertices' stores up to 9 vertices for every point on the line
  * 'instanced' uses a template to consume much less VRAM (requires gl+)
"""

import numpy as np

from ... import gloo
from ...color import ColorArray
from ..shaders import Function, Variable
from ..visual import Visual


_CAPS = {'butt': 1, 'square': 2, 'round': 3}
_CAP_ALIASES = {None: 'butt', 'none': 'butt'}
_JOINS = {'miter': 0, 'round': 4, 'bevel': 5}

# Each segment a -> b is drawn from a template of vertex "slots". First a
# quad (slots 0-3), extruded to the -1 and +1 sides of the path:
#
#     1 -------------------- 3       +1 side
#     | `-._                 |
#     |     `-._             |
#     a         `-._         b
#     |             `-._     |
#     |                 `-._ |
#     0 -------------------- 2       -1 side
#
# Then, where b is a miter join, a fan (slots 4-8) filling the miter up to
# the clip line at miter_limit half widths from b. For a hairpin turn:
#
#                         5 ----------------------- 6
#                         |                   _.-'` |
#     this segment        |             _.-'`       |
#     ----------------->  |       _.-'`             |
#                         | _.-'`                   |
#                         4                         |  <- miter clip
#                         | `'-._                   |     line
#     <-----------------  |       `'-._             |
#     next segment        |             `'-._       |
#                         |                   `'-._ |
#                         8 ----------------------- 7
#
# 4 is b, or the inner miter point if it lies within both segments
# 5 and 8 are the outer corners of this segment *and* the next one
# 6 and 7 are where their outer edges meet the clip line
# Where the miter is within the limit, the whole fan collapses.
_QUAD = [
    0, 1, 2,
    2, 1, 3,
]
_FAN = [
    4, 5, 6,
    4, 6, 7,
    4, 7, 8,
]

# One instance per window of four consecutive points (prev, a, b, next),
# which draws the segment a -> b. The points are views of the point buffer
# at offsets 0-3, and the colors views of the color buffer at offsets 1 and
# 2 (or uniforms).
_INSTANCED_HOOKS = dict(
    vertex_slot="float vertex_slot() { return $slot; }",
    segment_flags="float segment_flags() { return $flags; }",
    vertex_point="""
vec3 vertex_point(float slot, float k) {
    // position in the window: the vertex is at a (1) or b (2)
    float i = k + (slot > 1.5 ? 2.0 : 1.0);
    if (i < 0.5) {
        return $prev;
    } else if (i < 1.5) {
        return $point_a;
    } else if (i < 2.5) {
        return $point_b;
    }
    return $next;
}
""",
    vertex_color="""
vec2 vertex_color(float slot) {
    return slot > 1.5 ? $color_b : $color_a;
}
""",
)

# Every template vertex of every window, with $info packing the slot, flags
# and alpha. The windows are consecutive, so the same point (a or b) in the
# previous and next windows are the vertex's neighbors: the three positions
# are views of one buffer, offset by a window.
_VERTICES_HOOKS = dict(
    vertex_slot="float vertex_slot() { return mod($info, 16.0); }",
    segment_flags="""
float segment_flags() {
    return mod(floor($info / 16.0), 64.0);
}
""",
    vertex_point="""
vec3 vertex_point(float slot, float k) {
    if (k < -0.5) {
        return $prev;
    } else if (k < 0.5) {
        return $position;
    }
    return $next;
}
""",
    vertex_color="""
vec2 vertex_color(float slot) {
    return vec2($rgb, floor($info / 1024.0));
}
""",
)

_HOOKS = {'instanced': _INSTANCED_HOOKS, 'vertices': _VERTICES_HOOKS}

_VERTEX_SHADER = """
// half the line width: in px, or in scene units if u_scaling
uniform float u_half_width;
uniform bool u_scaling;
// limits of the line width in px (negative: no limit)
uniform vec2 u_width_limits;
uniform float u_miter_limit;
// width of the antialiased edge in px (0 disables antialiasing)
uniform float u_antialias;

varying vec4 v_color;
varying vec3 v_uvw;
varying float v_seg_len;
varying vec2 v_caps;
// join fans only (all multiplied by w, like v_uvw). Miter and bevel: signed
// distances (px) past the outer edge of the incoming and outgoing segments
// and along the miter direction, and 1 + the distance of the clip line in
// half widths. Round: distances across the incoming and outgoing segments,
// 0 and -1, and in v_join_t, distances past the end of the incoming segment
// and before the start of the outgoing one.
varying vec4 v_join;
varying vec2 v_join_t;
// half width in px (multiplied by w, like v_uvw)
varying float v_half_width;

// Signed distance to the GL near plane (z = -w); > 0 is in front.
float near_dist(vec4 p) {
    return p.z + p.w;
}

// Move p along the segment p -> q onto the near plane if p is behind it.
// Assumes q is in front of the near plane.
vec4 clip_near(vec4 p, vec4 q) {
    float dp = near_dist(p);
    if (dp >= 0.0) {
        return p;
    }
    float dq = near_dist(q);
    // slightly in front of the plane so that w > 0 after clipping
    float t = (dp - 1e-6 * abs(dq)) / (dp - dq);
    return mix(p, q, t);
}

// Half the line width in px at a point in document coordinates.
float half_width_px(vec4 doc) {
    float hw = u_half_width;
    if (u_scaling) {
        // Scene units per px at the point's depth: map a step
        // of 100 px along the screen's x axis back to the scene.
        vec4 a = $doc_to_scene(doc);
        vec4 b = $doc_to_scene(doc + vec4(100.0 * doc.w, 0.0, 0.0, 0.0));
        float units_per_px = length(b.xyz / b.w - a.xyz / a.w) / 100.0;
        hw /= max(units_per_px, 1e-30);
    }
    if (u_width_limits.x >= 0.0) {
        hw = max(hw, 0.5 * u_width_limits.x);
    }
    if (u_width_limits.y >= 0.0) {
        hw = min(hw, 0.5 * u_width_limits.y);
    }
    return hw;
}

vec2 perp(vec2 v) {
    return vec2(-v.y, v.x);
}

void main() {
    float slot = $vertex_slot();
    float flags = $segment_flags();
    bool on_b = slot > 1.5;
    vec3 p_prev = $vertex_point(slot, -1.0);
    vec3 p_curr = $vertex_point(slot, 0.0);
    vec3 p_next = $vertex_point(slot, 1.0);
    vec2 packed_color = $vertex_color(slot);
    // Cap codes for the start (x) and end (y) of the segment:
    // 0 = miter join, 1 = butt cap, 2 = square cap, 3 = round cap,
    // 4 = round join, 5 = bevel join
    vec2 seg_caps = vec2(mod(flags, 8.0), floor(flags / 8.0));
    // The code at this vertex's end of the segment (fans: the join they
    // fill, at b)
    float end_code = on_b ? seg_caps.y : seg_caps.x;
    bool capped = end_code > 0.5 && end_code < 3.5;
    // vertex is the end of its segment (b), so its partner is p_prev
    // (the fan's last two slots belong to the next segment)
    bool is_end = on_b && slot < 6.5;
    bool is_join = slot > 3.5;
    // Segment vertices: +1 / -1, which side of the path to extrude to.
    // Fan vertices: role 0 = center, 1 = outer corner of the vertex's
    // segment, 2 = where that corner's edge meets the miter clip line.
    float side = is_join ? min(slot - 4.0, 9.0 - slot) :
        2.0 * mod(slot, 2.0) - 1.0;
    // Not a segment, or a fan where there is no join (but a cap).
    if (flags < 0.0 || (is_join && capped)) {
        gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
        return;
    }
    // Capped ends have no neighbor (whatever is there belongs to another
    // run of segments).
    if (capped) {
        if (on_b) {
            p_next = p_curr;
        } else {
            p_prev = p_curr;
        }
    }
    v_color = vec4(mod(floor(packed_color.x / vec3(65536.0, 256.0, 1.0)),
                       256.0), packed_color.y) / 255.0;

    vec4 curr = $transform(vec4(p_curr, 1.0));
    vec4 prev = $transform(vec4(p_prev, 1.0));
    vec4 next = $transform(vec4(p_next, 1.0));

    vec4 partner = is_end ? prev : next;

    // Collapse outside the clip volume: segments entirely behind the camera,
    // and join triangles whose join point is behind the camera.
    bool curr_behind = near_dist(curr) < 0.0;
    bool partner_behind = near_dist(partner) < 0.0;
    if ((curr_behind && partner_behind) || (is_join && curr_behind)) {
        gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
        return;
    }

    // Clip the segment to the near plane. Both of its ends compute the same
    // clipped segment, so they agree on its screen-space frame below.
    vec4 curr_c = clip_near(curr, partner);
    vec4 partner_c = clip_near(partner, curr);

    // If this vertex is behind the camera it slides along its own segment
    // onto the near plane. The join with the other neighbor is invisible,
    // so the vertex is then treated as an endpoint of its segment.
    if (curr_behind) {
        if (is_end) {
            next = curr_c;
        } else {
            prev = curr_c;
        }
    }
    prev = clip_near(prev, curr);
    next = clip_near(next, curr);
    curr = curr_c;
    float hw = half_width_px(curr);

    // Screen positions in document (logical pixel) coordinates
    vec2 s_curr = curr.xy / curr.w;
    vec2 d_in = s_curr - prev.xy / prev.w;
    vec2 d_out = next.xy / next.w - s_curr;
    float l_in = length(d_in);
    float l_out = length(d_out);
    // Directions shorter than this (in px) are considered degenerate:
    // open endpoints (neighbor == self), repeated points, or segments
    // viewed exactly end-on.
    const float eps = 1e-4;
    bool has_in = l_in > eps;
    bool has_out = l_out > eps;

    // Screen-space frame of this vertex's segment: start, tangent, normal.
    vec2 s_partner = partner_c.xy / partner_c.w;
    vec2 s_start = is_end ? s_partner : s_curr;
    vec2 seg = is_end ? s_curr - s_partner : s_partner - s_curr;
    float seg_len = length(seg);
    // A segment viewed end-on has no direction; any frame will do.
    vec2 t_seg = seg_len > eps ? seg / seg_len : vec2(1.0, 0.0);
    vec2 n_seg = perp(t_seg);

    // Ends clipped by the near plane are not real ends: no caps there.
    // Join fans never have caps, and joins are 0 (segments end where their
    // joins' fans start, bounded by their geometry like miter joins).
    vec2 caps = is_join ? vec2(0.0) : seg_caps;
    caps *= vec2(lessThan(caps, vec2(3.5)));
    bool start_behind = is_end ? partner_behind : curr_behind;
    bool end_behind = is_end ? curr_behind : partner_behind;
    if (start_behind) {
        caps.x = 0.0;
    }
    if (end_behind) {
        caps.y = 0.0;
    }
    float cap = is_end ? caps.y : caps.x;
    // (if this vertex is behind the camera, it has no join to draw)
    bool round_join = end_code > 3.5 && end_code < 4.5;
    bool bevel = end_code > 4.5;

    // Half extent of the geometry: half width plus room for the antialiased
    // edge.
    float R = hw + u_antialias;
    vec2 pos;
    v_join = vec4(0.0);
    v_join_t = vec2(0.0);

    if (has_in && has_out) {
        vec2 t_in = d_in / l_in;
        vec2 t_out = d_out / l_out;
        vec2 n_in = perp(t_in);
        vec2 n_out = perp(t_out);
        // which side (sign of side) is the outside of the turn
        float turn = t_in.x * t_out.y - t_in.y * t_out.x;
        float outer = turn >= 0.0 ? -1.0 : 1.0;

        vec2 bisector = t_in + t_out;
        bool has_miter = dot(bisector, bisector) > 1e-6;
        vec2 n_miter = has_miter ? perp(normalize(bisector)) : n_in;
        // miter length as a multiple of R (doubling back: infinite)
        float miter_len = has_miter ?
            1.0 / max(dot(n_miter, n_in), 1e-6) : 1e30;

        if (miter_len <= u_miter_limit && !bevel && !round_join) {
            // Plain miter: both segments end on the miter line.
            pos = s_curr + n_miter * (R * miter_len * side);
            if (is_join) {
                pos = s_curr;  // no fan needed
            }
        } else {
            // Clipped miter, bevel or round join: the segments keep their
            // own normals on the outside of the turn, and a fan fills the
            // miter up to the clip line: at u_miter_limit half widths from
            // the join point, through the outer corners for a bevel, or at
            // one half width, around the arc of a round join.
            vec2 n_own = is_end ? n_in : n_out;
            vec2 corner = s_curr + n_own * (R * outer);
            // On the inside, the segments still meet at the miter point if
            // it lies within both of them (no overlap, so translucent lines
            // don't darken there); otherwise they overlap.
            vec2 inner_miter = s_curr - n_miter * (R * miter_len * outer);
            bool inner_ok = has_miter && length(inner_miter - s_curr) *
                abs(dot(n_miter, t_in)) <= min(l_in, l_out);
            vec2 inner = inner_ok ? inner_miter : s_curr - n_own * (R * outer);

            // Direction of the miter (out of the corner) and the edge
            // direction from this vertex's corner towards the clip line.
            vec2 m = t_in - t_out;
            m = dot(m, m) > 1e-12 ? normalize(m) : n_miter * outer;
            vec2 edge = is_end ? t_in : -t_out;
            // clip line distance from the join point, in half widths
            float limit = bevel ? dot(n_in * outer, m) :
                round_join ? 1.0 : u_miter_limit;
            float clip_dist = limit * hw + u_antialias;
            float s = max((clip_dist - dot(corner - s_curr, m)) /
                          max(dot(edge, m), 1e-6), 0.0);

            if (!is_join) {
                pos = side == outer ? corner : inner;
            } else if (side < 0.5) {
                pos = inner_ok ? inner : s_curr;
            } else if (side < 1.5) {
                pos = corner;
            } else {
                pos = corner + edge * s;
            }
            vec2 r = pos - s_curr;
            if (is_join && round_join) {
                v_join = vec4(dot(r, n_in), dot(r, n_out), 0.0, -1.0) *
                    curr.w;
                v_join_t = vec2(dot(r, t_in), -dot(r, t_out)) * curr.w;
            } else if (is_join) {
                v_join = vec4(dot(r, n_in * outer), dot(r, n_out * outer),
                              dot(r, m), 1.0 + limit) * curr.w;
            }
        }
    } else {
        // Open end (or no direction on one side): use the segment normal.
        vec2 normal = n_seg;
        if (has_in) {
            normal = perp(d_in / l_in);
        } else if (has_out) {
            normal = perp(d_out / l_out);
        }
        pos = s_curr + normal * (R * side);
    }

    // Push capped ends outward by the cap length (plus antialiasing).
    if (cap > 0.5) {
        float cap_len = cap > 1.5 ? hw : 0.0;
        pos += t_seg * ((is_end ? 1.0 : -1.0) * (cap_len + u_antialias));
    }

    // Exact position relative to the segment in pixels: along (u) and
    // across (v). These are linear in screen space, so they are passed
    // multiplied by w and divided again per fragment to undo the
    // perspective-correct interpolation of varyings.
    vec2 rel = pos - s_start;
    v_uvw = vec3(dot(rel, t_seg), dot(rel, n_seg), 1.0) * curr.w;
    v_seg_len = seg_len;
    v_half_width = hw * curr.w;
    v_caps = caps;

    vec4 doc = vec4(pos * curr.w, curr.z, curr.w);
    gl_Position = $px_ndc_transform($doc_px_transform(doc));
}
"""

_FRAGMENT_SHADER = """
uniform float u_antialias;
// 0: draw everything, 1: only the fully covered core, 2: only the
// antialiased fringe (see ProjectedLineVisual.draw)
uniform int u_pass;

varying vec4 v_color;
varying vec3 v_uvw;
varying float v_seg_len;
varying vec2 v_caps;
varying vec4 v_join;
varying vec2 v_join_t;
varying float v_half_width;

void main() {
    float u = v_uvw.x / v_uvw.z;
    float d = abs(v_uvw.y / v_uvw.z);
    float hw = v_half_width / v_uvw.z;

    // Distance past the end of the segment, and the cap at that end.
    float beyond = 0.0;
    float cap = 0.0;
    if (u < 0.0) {
        beyond = -u;
        cap = v_caps.x;
    } else if (u > v_seg_len) {
        beyond = u - v_seg_len;
        cap = v_caps.y;
    }

    // Signed distance (in px) to the outline of the stroke.
    float dist;
    if (cap > 2.5) {         // round
        dist = length(vec2(beyond, d)) - hw;
    } else if (cap > 1.5) {  // square
        dist = max(beyond, d) - hw;
    } else if (cap > 0.5) {  // butt
        dist = max(beyond, d - hw);
    } else {                 // miter join: its geometry bounds the stroke
        dist = d - hw;
    }
    vec4 j = v_join / v_uvw.z;
    if (j.w < -0.5) {
        // Round join fan: within a half width of the join point, or inside
        // either segment (near the inner corner, the fan covers parts of the
        // segments' bodies that their quads, cut diagonally, leave out).
        vec2 t = v_join_t / v_uvw.z;
        dist = min(length(vec2(t.x, j.x)) - hw,
                   min(max(t.x, abs(j.x) - hw), max(t.y, abs(j.y) - hw)));
    } else if (j.w > 0.5) {
        // Clipped-miter or bevel fan: inside both outer edges and the clip
        // line, and inside the inner edge of at least one segment (the
        // fan's center can be where the inner edges of the *extruded*
        // geometry meet, past the stroke's inner corner).
        dist = max(max(j.x, j.y) - hw, j.z - (j.w - 1.0) * hw);
        dist = max(dist, min(-j.x, -j.y) - hw);
    }

    float coverage;
    if (u_antialias > 0.0) {
        coverage = clamp(0.5 - dist / u_antialias, 0.0, 1.0);
    } else {
        coverage = dist <= 0.0 ? 1.0 : 0.0;
    }
    if (coverage <= 0.0 || (u_pass == 1 && coverage < 1.0) ||
            (u_pass == 2 && coverage >= 1.0)) {
        discard;
    }
    gl_FragColor = vec4(v_color.rgb, v_color.a * coverage);
}
"""


class ProjectedLineVisual(Visual):
    """Thick lines extruded in screen space, for 2D and 3D scenes.

    Each vertex is projected to the screen together with its neighbors and
    extruded perpendicular to the path, so the line keeps a constant width
    at any depth while still being depth-tested against the rest of the scene.

    Opaque lines write to the depth buffer so they occlude each other
    correctly. When antialiased, they are drawn in two passes: first the
    fully covered core with depth writes, then the antialiased fringe
    without. Translucent lines never write depth, so overlapping parts blend
    instead of occluding each other (including at joins).

    As with other translucent visuals, draw translucent lines after the
    opaque objects they may be in front of (e.g. with a higher ``order``),
    or those objects will be drawn over them. This includes anti-aliasing;
    otherwise lines will lose anti-aliasing in front of opaque objects.

    Parameters
    ----------
    pos : array
        Array of shape (N, 2) or (N, 3) specifying vertex coordinates.
    color : Color, tuple, or array
        The color to use when drawing the line. If an array is given, it
        must be of shape (N, 4) and provide one rgba color per vertex.
    width : float
        The width of the line: in (logical) pixels, or in scene units
        depending on `scaling`.
    connect : str or array
        Determines which vertices are connected by lines.

            * "strip" connects each vertex to the next. If the first and
              last positions are equal the line is closed.
            * "segments" draws each pair of vertices as an independent
              segment.
            * int numpy arrays of shape (M, 2) specify the exact segments.
              Consecutive segments that share an endpoint are joined.
            * bool numpy arrays of shape (N,) specify which _adjacent_ pairs
              to connect (index i connects vertex i to i + 1).

    join : {'miter', 'round', 'bevel'}
        How consecutive segments are joined.

            * "miter" extends the edges of both segments until they meet,
              cutting them off at `miter_limit` (SVG 2's "miter-clip").
              Unlike SVG's and matplotlib's "miter", sharper joins are not
              drawn as bevels, which would make the tip pop in and out as
              the view rotates.
            * "round" rounds the outside of each join.
            * "bevel" cuts the outside of each join off straight across,
              between the outer corners of the two segments.

    caps : str, None or tuple
        The shape of the open ends of the line: "butt" (flat, at the
        endpoint; None and "none" are aliases), "square" (flat, extended by
        half the width) or "round". A (start, end) tuple sets the first and
        last end of each connected run of segments separately.
    miter_limit : float
        Maximum length of a miter join, as a multiple of the half width
        (at least 1). Longer miters are cut off at this length. The default
        of 2 clips joins that turn by more than 120 degrees.
    antialias : float or bool
        Width in pixels of the antialiased (feathered) edge; 0 or False
        disables antialiasing, True is the same as 1.
    scaling : {'fixed', 'scene'}
        How the width scales. "fixed" (default) keeps it constant in
        pixels. "scene" measures it in scene units, so the line gets wider
        when zooming in and narrower with distance in perspective, like a
        tube.
    canvas_width_limits : tuple or None
        (min, max) width of the line in (logical) pixels, mostly to keep
        scaled lines visible and not too wide when zooming. Either can be
        None for no limit.
    method : {None, 'instanced', 'vertices'}
        How the line is drawn. 'instanced' draws each segment as an
        instance of a small template, and stores only the points (about 16
        bytes per point, 24 with per-point colors). It requires the gl+
        backend (``vispy.gloo.gl.use_gl('gl+')``). 'vertices' stores every
        vertex (about 200 bytes per point). None (default) uses
        'instanced' if the current backend supports it.
    """

    def __init__(self, pos=None, color=(0.5, 0.5, 0.5, 1), width=1,
                 connect='strip', join='miter', caps='butt', miter_limit=2.0,
                 antialias=1.0, scaling='fixed', canvas_width_limits=None,
                 method=None):
        if method is None:
            method = ('instanced' if hasattr(gloo.gl, 'glVertexAttribDivisor')
                      else 'vertices')
        if method not in _HOOKS:
            raise ValueError("method must be 'instanced' or 'vertices', got "
                             "%r" % (method,))
        self._method = method
        self._vbo = gloo.VertexBuffer()       # positions
        # instanced: flags per segment; vertices: slot, flags and alpha
        self._info_vbo = gloo.VertexBuffer()
        # per-point colors only. instanced: (rgb, alpha); vertices: rgb
        self._color_vbo = gloo.VertexBuffer()
        self._slot_vbo = gloo.VertexBuffer()

        self._pos = None
        self._bounds = None
        # the layout of the segments, from _bake
        self._baked = None
        self._need_bake = False
        self._need_upload = False

        Visual.__init__(self, vcode=_VERTEX_SHADER, fcode=_FRAGMENT_SHADER)
        # The data the hooks read, shared between hooks that read the same
        # attribute (or uniform), set by _upload.
        self._vars = {}
        for hook, code in _HOOKS[method].items():
            func = Function(code)
            for name in func.template_vars:
                func[name] = self._vars.setdefault(name, Variable(name))
            self.shared_program.vert[hook] = func
        self.set_gl_state('translucent', depth_test=True, cull_face=False)
        self._draw_mode = 'triangles'
        self._index_buffer = gloo.IndexBuffer()

        self.join = join
        self.caps = caps
        self.miter_limit = miter_limit
        self.antialias = antialias
        self.scaling = scaling
        self.canvas_width_limits = canvas_width_limits
        self.set_data(pos=pos, color=color, width=width, connect=connect)

    def set_data(self, pos=None, color=None, width=None, connect=None):
        """Set the data used to draw this visual.

        See :class:`ProjectedLineVisual` for a description of the arguments.
        Arguments that are None are left unchanged.
        """
        if pos is not None:
            pos = np.asarray(pos, dtype=np.float32)
            if pos.ndim != 2 or pos.shape[1] not in (2, 3):
                raise ValueError('pos must have shape (N, 2) or (N, 3), '
                                 'got %r' % (pos.shape,))
            if pos.shape[1] == 2:
                pos = np.column_stack(
                    [pos, np.zeros(len(pos), dtype=np.float32)])
            self._pos = pos
            self._bounds = None
            self._need_bake = True
        if connect is not None:
            self._connect = connect
            self._need_bake = True
        if color is not None:
            self._color = ColorArray(color).rgba
            self._opaque = bool(np.all(self._color[:, 3] >= 1.0))
            self._need_upload = True
        if width is not None:
            self._width = float(width)
            self.shared_program['u_half_width'] = self._width / 2.0
        self.update()

    @property
    def pos(self):
        """The (N, 3) float32 vertex positions (2D input gets z = 0)."""
        return self._pos

    @property
    def color(self):
        """The rgba colors: (1, 4) for a single color, or (N, 4)."""
        return self._color

    @property
    def width(self):
        """The width of the line, in pixels or scene units (see scaling)."""
        return self._width

    @width.setter
    def width(self, width):
        self.set_data(width=width)

    @property
    def connect(self):
        """Which vertices are connected (see ProjectedLineVisual)."""
        return self._connect

    @property
    def join(self):
        """How segments are joined: 'miter', 'round' or 'bevel'."""
        return self._join

    @join.setter
    def join(self, join):
        if join not in _JOINS:
            raise ValueError("join must be 'miter', 'round' or 'bevel', got "
                             "%r" % (join,))
        self._join = join
        self._need_bake = True
        self.update()

    @property
    def caps(self):
        """The (start, end) shapes of the open ends of the line."""
        return self._caps

    @caps.setter
    def caps(self, caps):
        if caps is None or isinstance(caps, str):
            caps = (caps, caps)
        caps = tuple(_CAP_ALIASES.get(c, c) for c in caps)
        if len(caps) != 2 or any(c not in _CAPS for c in caps):
            raise ValueError('caps must be one of %s (or None) or a (start, '
                             'end) tuple of them, got %r'
                             % (sorted(_CAPS), caps))
        self._caps = caps
        self._need_bake = True
        self.update()

    @property
    def miter_limit(self):
        """Maximum miter length, as a multiple of the half width."""
        return self._miter_limit

    @miter_limit.setter
    def miter_limit(self, value):
        value = float(value)
        if value < 1:
            raise ValueError('miter_limit must be >= 1, got %r' % value)
        self._miter_limit = value
        self.shared_program['u_miter_limit'] = value
        self.update()

    @property
    def antialias(self):
        """Width in pixels of the antialiased edge (0 for none)."""
        return self._antialias

    @antialias.setter
    def antialias(self, value):
        value = float(value)
        if value < 0:
            raise ValueError('antialias must be >= 0, got %r' % value)
        self._antialias = value
        self.shared_program['u_antialias'] = value
        self.update()

    @property
    def scaling(self):
        """How the width scales: 'fixed' or 'scene'."""
        return self._scaling

    @scaling.setter
    def scaling(self, value):
        if value not in ('fixed', 'scene'):
            raise ValueError("scaling must be 'fixed' or 'scene', got %r"
                             % (value,))
        self._scaling = value
        self.shared_program['u_scaling'] = value == 'scene'
        self.update()

    @property
    def canvas_width_limits(self):
        """(min, max) width of the line in pixels, or None for no limits."""
        return self._canvas_width_limits

    @canvas_width_limits.setter
    def canvas_width_limits(self, value):
        limits = (None, None) if value is None else tuple(value)
        if len(limits) != 2 or any(v is not None and v < 0 for v in limits):
            raise ValueError('canvas_width_limits must be None or a (min, '
                             'max) tuple of widths >= 0 or None, got %r'
                             % (value,))
        if None not in limits and limits[0] > limits[1]:
            raise ValueError('canvas_width_limits min must be <= max')
        self._canvas_width_limits = None if value is None else limits
        self.shared_program['u_width_limits'] = tuple(
            -1.0 if v is None else float(v) for v in limits)
        self.update()

    def _segments(self):
        """Return an (M, 2) array of segment vertex index pairs."""
        n = len(self._pos)
        connect = self._connect
        if isinstance(connect, str):
            if connect == 'strip':
                idx = np.arange(n - 1, dtype=np.int64)
                return np.column_stack([idx, idx + 1])
            elif connect == 'segments':
                if n % 2:
                    raise ValueError("connect='segments' requires an even "
                                     "number of vertices")
                return np.arange(n, dtype=np.int64).reshape(-1, 2)
            raise ValueError('Invalid connect mode: %r' % connect)
        connect = np.asarray(connect)
        if connect.ndim == 1 and connect.dtype == bool:
            if len(connect) != n:
                raise ValueError('bool connect array must have length %d, '
                                 'got %d' % (n, len(connect)))
            idx = np.nonzero(connect[:n - 1])[0].astype(np.int64)
            return np.column_stack([idx, idx + 1])
        if connect.ndim == 2 and connect.shape[1] == 2:
            seg = connect.astype(np.int64)
            if seg.size and (seg.min() < 0 or seg.max() >= n):
                raise ValueError('connect indices out of range')
            return seg
        raise TypeError('Invalid connect array of shape %r and dtype %r'
                        % (connect.shape, connect.dtype))

    def _bake(self):
        """Lay out the segments for drawing.

        Consecutive segments that share an endpoint form runs, whose points
        are laid out consecutively (closed runs also get the points across
        the seam at both ends), so that each window of four consecutive
        points holds a segment and its neighbors.

        Returns the indices of the points in drawing order, padded by one
        point at each end, the flags of each window (start cap + 8 * end
        cap, or -1 if its middle points aren't a segment), and the number of
        template slots to draw per window.
        """
        pos = self._pos
        seg = self._segments()
        m = len(seg)
        if m == 0:
            return None
        a, b = seg[:, 0], seg[:, 1]

        # Pairs of (incoming, outgoing) segment ids that share a join.
        join_in = np.nonzero(b[:-1] == a[1:])[0]
        join_out = join_in + 1

        # Runs start at segments not joined to their predecessor. Close runs
        # whose last point coincides with their first point.
        starts = np.ones(m, dtype=bool)
        starts[join_out] = False
        start_ids = np.nonzero(starts)[0]
        end_ids = np.append(start_ids[1:] - 1, m - 1)
        closed = (end_ids > start_ids) & (
            (b[end_ids] == a[start_ids]) |
            np.all(pos[b[end_ids]] == pos[a[start_ids]], axis=1))
        join_in = np.concatenate([join_in, end_ids[closed]])
        join_out = np.concatenate([join_out, start_ids[closed]])

        # Cap codes: run ends get the requested caps, joined ends the join.
        caps = np.empty((m, 2), dtype=np.float32)
        caps[:] = [_CAPS[c] for c in self._caps]
        caps[join_out, 0] = caps[join_in, 1] = _JOINS[self._join]

        # Points in drawing order, sorted by run position: [the point
        # before a closed run], the start of each segment, the end of the
        # run, [the point after a closed run].
        keys = np.concatenate([4 * np.arange(m) + 1, 4 * end_ids + 2,
                               4 * start_ids[closed], 4 * end_ids[closed] + 3])
        vals = np.concatenate([a, b[end_ids], a[end_ids[closed]],
                               b[start_ids[closed]]])
        # The keys are unique and below 4 * m: place them instead of sorting.
        rank = np.full(4 * m, -1, dtype=np.intp)
        rank[keys] = np.arange(len(keys))
        order = rank[rank >= 0]
        pts = np.concatenate([vals[order[:1]], vals[order],
                              vals[order[-1:]]])
        # Window w is pts[w:w + 4], so its segment starts at sorted point w.
        flags = np.full(len(pts) - 3, -1, dtype=np.float32)
        flags[np.nonzero(order < m)[0]] = caps[:, 0] + 8 * caps[:, 1]
        n_slots = 9 if len(join_in) else 4  # fans for the joins
        return pts, flags, n_slots

    def _upload(self, pts, flags, n_slots):
        color = self._color
        if len(color) not in (1, len(self._pos)):
            raise ValueError('Color length %d does not match number of '
                             'vertices %d' % (len(color), len(self._pos)))
        # Colors packed as (rgb, alpha) with 8 bits per channel, which floats
        # hold exactly. (np.take is faster than fancy indexing.)
        rgba = np.round(np.clip(color, 0, 1) * 255).astype(np.int32)
        packed = np.column_stack([rgba[:, :3] @ [65536, 256, 1],
                                  rgba[:, 3]]).astype(np.float32)
        per_point = len(color) > 1
        if per_point:
            packed = np.take(packed, pts, axis=0)

        def bind(name, value):
            self._vars[name].value = value

        n = len(flags)
        pos = np.take(self._pos, pts, axis=0)
        slots = np.arange(n_slots, dtype=np.float32)
        template = np.array(_QUAD + (_FAN if n_slots > 4 else []), np.uint32)

        if self._method == 'instanced':
            self._vbo.set_data(pos)
            self._info_vbo.set_data(flags)
            names = ('prev', 'point_a', 'point_b', 'next')
            attrs = {name: self._vbo[k:k + n] for k, name in enumerate(names)}
            attrs['flags'] = self._info_vbo
            if per_point:
                self._color_vbo.set_data(packed)
                attrs['color_a'] = self._color_vbo[1:n + 1]
                attrs['color_b'] = self._color_vbo[2:n + 2]
            else:
                for name in ('color_a', 'color_b'):
                    bind(name, tuple(float(v) for v in packed[0]))
            for name, buf in attrs.items():
                buf.divisor = 1  # one per instance
                bind(name, buf)
            self._slot_vbo.set_data(slots)
            bind('slot', self._slot_vbo)
            self._index_buffer.set_data(template)
        else:
            def spread(values, first, count):
                # A block of vertices per window from the first: slots 0-1
                # at its point a, the others at b.
                out = np.empty((count, n_slots) + values.shape[1:],
                               values.dtype)
                out[:, :2] = values[first:first + count, None]
                out[:, 2:] = values[first + 1:first + count + 1, None]
                return out

            # One block per window, plus one before and after so that the
            # neighbors of each vertex are one block away.
            self._vbo.set_data(spread(pos, 0, n + 2).reshape(-1, 3))
            bind('prev', self._vbo[:n * n_slots])
            bind('position', self._vbo[n_slots:(n + 1) * n_slots])
            bind('next', self._vbo[2 * n_slots:])
            alpha = spread(packed[:, 1], 1, n) if per_point else packed[0, 1]
            info = slots + 16 * np.maximum(flags, 0)[:, None] + 1024 * alpha
            self._info_vbo.set_data(info.ravel())
            bind('info', self._info_vbo)
            if per_point:
                self._color_vbo.set_data(spread(packed[:, 0], 1, n).ravel())
                bind('rgb', self._color_vbo)
            else:
                bind('rgb', float(packed[0, 0]))
            windows = np.nonzero(flags >= 0)[0].astype(np.uint32)
            self._index_buffer.set_data(
                (windows[:, None] * n_slots + template).ravel())

    def _prepare_transforms(self, view):
        vert = view.view_program.vert
        vert['transform'] = view.get_transform('visual', 'document')
        vert['doc_px_transform'] = view.get_transform('document',
                                                      'framebuffer')
        vert['px_ndc_transform'] = view.get_transform('framebuffer',
                                                      'render')
        vert['doc_to_scene'] = view.get_transform('document', 'scene')

    def _prepare_draw(self, view):
        if self._pos is None or len(self._pos) < 2 or self._width <= 0:
            return False

        if self._need_bake:
            self._baked = self._bake()
            self._need_bake = False
            self._need_upload = True
        if self._baked is None:
            return False
        if self._need_upload:
            # (color changes only need this)
            self._upload(*self._baked)
            self._need_upload = False

    def draw(self):
        # Translucent lines must not write depth: overlapping parts of the
        # same line (joins, self-intersections, edge-on views) would z-fight
        # and randomly hide each other. They are still occluded by opaque
        # geometry since the depth test stays on.
        #
        # Opaque antialiased lines are drawn in two passes: the core with
        # depth writes, then the translucent fringe (still depth tested)
        # without, so the fringe doesn't hide whatever is drawn behind it
        # later and leave a dark outline.
        if not self._opaque or self._antialias == 0:
            passes = ((0, self._opaque),)
        else:
            passes = ((1, True), (2, False))
        try:
            for pass_, depth_mask in passes:
                self.update_gl_state(depth_mask=depth_mask)
                self.shared_program['u_pass'] = pass_
                Visual.draw(self)
        finally:
            # Other visuals don't set the depth mask and assume it is on.
            # Left off, it also stops the next frame's glClear from
            # clearing the depth buffer.
            gloo.set_depth_mask(True)

    def _compute_bounds(self, axis, view):
        if self._pos is None or len(self._pos) == 0:
            return None
        if self._bounds is None:
            self._bounds = [(self._pos[:, d].min(), self._pos[:, d].max())
                            for d in range(3)]
        return self._bounds[axis]
