import math

from geometry import bounding_box


def test_bounding_box_positive_radius():
    lat, lon = 51.5, -0.1
    lamin, lamax, lomin, lomax = bounding_box(lat, lon, 10)
    assert lamax > lamin
    assert lomax > lomin
    assert math.isclose((lamax - lamin) * 110.574 / 2, 10, rel_tol=0.05)


def test_bounding_box_raises_on_zero():
    try:
        bounding_box(51.5, -0.1, 0)
    except ValueError:
        return
    assert False, "Expected ValueError when radius is not positive"
