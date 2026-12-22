"""Derived tight bounds (document-geometry-v1, extractor 1.1.0) against analytic values and dense sampling.

The reference here is independent of the implementation: closed-form extrema where they exist, and the
envelope of 20,001 evaluated points per curve otherwise. Coordinates are page centipoints (y down).
"""

import pytest

from document_extraction.geometry import Segment, tight_bounds


def seg(op, *pts):
    return Segment(op, tuple(pts))


def cubic(p0, p1, p2, p3, t):
    u = 1 - t
    return tuple(u ** 3 * a + 3 * u * u * t * b + 3 * u * t * t * c + t ** 3 * d for a, b, c, d in zip(p0, p1, p2, p3))


def sampled(segments, n=20_000):
    """Envelope of densely evaluated points: an independent lower bound on the true extent."""
    pts, current, start = [], None, None
    for s in segments:
        if s.op == "m":
            current = start = s.points[0]
            pts.append(current)
        elif s.op == "l":
            current = s.points[0]
            pts.append(current)
        elif s.op in "cvy":
            p1, p2, p3 = {"c": lambda: s.points, "v": lambda: (current, *s.points),
                          "y": lambda: (s.points[0], s.points[1], s.points[1])}[s.op]()
            pts += [cubic(current, p1, p2, p3, i / n) for i in range(n + 1)]
            current = p3
        elif s.op == "h":
            current = start
    return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))


def hull(segments):
    pts = [p for s in segments for p in s.points]
    return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))


def assert_tight(segments, slack=1.0):
    box = tight_bounds(segments)
    env = sampled(segments)
    h = hull(segments)
    assert box[0] <= env[0] and box[1] <= env[1] and box[2] >= env[2] and box[3] >= env[3], (box, env)   # encloses
    assert max(env[0] - box[0], env[1] - box[1], box[2] - env[2], box[3] - env[3]) <= slack, (box, env)     # tight
    assert h[0] <= box[0] and h[1] <= box[1] and box[2] <= h[2] and box[3] <= h[3]                       # within hull
    return box


def test_straight_paths_are_exact_and_equal_the_hull():
    path = (seg("m", (100, 100)), seg("l", (500, 300)), seg("l", (200, 900)), seg("h"))
    assert tight_bounds(path) == hull(path) == (100, 100, 500, 900)


def test_symmetric_arch_has_its_closed_form_extremum():
    # y(t) of m(0,0) c(0,-400 / 400,-400 / 400,0): min y = -400 * 3/4 = -300 exactly at t = 1/2
    path = (seg("m", (0, 0)), seg("c", (0, -400), (400, -400), (400, 0)))
    assert tight_bounds(path) == (0, -300, 400, 0)
    assert hull(path) == (0, -400, 400, 0)


def test_quadratic_expressed_as_an_elevated_cubic():
    # PDF has no quadratic operator; a quadratic q0, q1, q2 is drawn as cubic q0, q0+2/3(q1-q0), q2+2/3(q1-q2), q2.
    q0, q1, q2 = (0, 0), (300, 600), (600, 0)
    c1 = (q0[0] + 2 * (q1[0] - q0[0]) // 3, q0[1] + 2 * (q1[1] - q0[1]) // 3)
    c2 = (q2[0] + 2 * (q1[0] - q2[0]) // 3, q2[1] + 2 * (q1[1] - q2[1]) // 3)
    path = (seg("m", q0), seg("c", c1, c2, q2))
    assert tight_bounds(path) == (0, 0, 600, 300)          # quadratic apex: (q0 + 2 q1 + q2) / 4 = 300


def test_v_and_y_curves_use_their_implicit_control_points():
    # Asymmetric control point: v (cp1 = start) bulges late, y (cp2 = end) bulges early; both checked by sampling.
    v = (seg("m", (0, 0)), seg("v", (900, 400), (1000, 300)))
    y = (seg("m", (0, 0)), seg("y", (900, 400), (1000, 300)))
    assert assert_tight(v) != assert_tight(y)


@pytest.mark.parametrize("points", [
    ((0, 0), (300, 0), (-200, 0), (100, 0)),               # collinear, overshooting both ends
    ((0, 0), (0, 0), (0, 0), (0, 0)),                      # fully degenerate: a point
    ((0, 0), (0, 0), (100, 100), (100, 100)),              # control points on the endpoints: a straight segment
    ((0, 0), (1000, 1000), (0, 1000), (1000, 0)),          # cusp-like self-intersecting loop
    ((0, 0), (100, 0), (200, 0), (300, 0)),                # evenly spaced collinear: linear speed
    ((7, 3), (1234567, -9876543), (-7654321, 8765432), (11, 13)),   # large magnitudes
])
def test_degenerate_and_extreme_cubics(points):
    p0, p1, p2, p3 = points
    assert_tight((seg("m", p0), seg("c", p1, p2, p3)))


def test_fully_degenerate_curve_is_a_point_box():
    assert tight_bounds((seg("m", (5, 5)), seg("c", (5, 5), (5, 5), (5, 5)))) == (5, 5, 5, 5)


def test_rotated_coordinates_give_the_rotated_box():
    """An affine map of a Bezier is the Bezier of the mapped control points, so a 90 degree map swaps the axes."""
    path = (seg("m", (100, 200)), seg("c", (900, -300), (-400, 700), (600, 800)), seg("l", (650, 120)))
    rotate = lambda p: (p[1], -p[0])                      # noqa: E731
    turned = tuple(Segment(s.op, tuple(rotate(p) for p in s.points)) for s in path)
    x0, y0, x1, y1 = assert_tight(path)
    rx0, ry0, rx1, ry1 = assert_tight(turned)
    assert (rx0, rx1) == (y0, y1) and (ry0, ry1) == (-x1, -x0)


def test_random_cubics_are_enclosed_within_one_centipoint():
    import random

    rng = random.Random(20261222)
    for _ in range(200):
        pts = [(rng.randint(-50_000, 50_000), rng.randint(-50_000, 50_000)) for _ in range(4)]
        assert_tight((seg("m", pts[0]), seg("c", *pts[1:])))


def test_numerical_precision_on_near_tangent_extrema():
    # Extremum where the discriminant is tiny: control points nearly aligned with the endpoints' tangent.
    path = (seg("m", (0, 0)), seg("c", (1, 100000), (2, 100001), (3, 0)))
    assert_tight(path, slack=1.0)
    # A straight cubic whose extremum is exactly an integer is not widened.
    assert tight_bounds((seg("m", (0, 0)), seg("c", (0, -400), (400, -400), (400, 0))))[1] == -300


def test_empty_and_move_only_paths():
    assert tight_bounds(()) is None
    assert tight_bounds((seg("m", (4, 9)),)) == (4, 9, 4, 9)
