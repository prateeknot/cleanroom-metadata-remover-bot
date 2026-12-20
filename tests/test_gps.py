"""GPS conversion and formatting tests."""

from __future__ import annotations

from dataclasses import dataclass

from bot.core import gps


@dataclass
class FakeRational:
    numerator: int
    denominator: int


def test_rational_to_float_variants():
    assert gps.rational_to_float((1, 2)) == 0.5
    assert gps.rational_to_float(3) == 3.0
    assert gps.rational_to_float(2.5) == 2.5
    assert gps.rational_to_float("1/4") == 0.25
    assert gps.rational_to_float("0.75") == 0.75
    assert gps.rational_to_float(FakeRational(28, 1)) == 28.0
    assert gps.rational_to_float((1, 0)) is None
    assert gps.rational_to_float(None) is None
    assert gps.rational_to_float(True) is None
    assert gps.rational_to_float("nonsense") is None
    assert gps.rational_to_float("1/0") is None


def test_dms_to_decimal_north_east():
    value = gps.dms_to_decimal(((28, 1), (36, 1), (50, 1)), "N")
    assert value == 28 + 36 / 60 + 50 / 3600
    lon = gps.dms_to_decimal(((77, 1), (12, 1), (32, 1)), "E")
    assert lon == 77 + 12 / 60 + 32 / 3600


def test_dms_to_decimal_south_west_negative():
    assert gps.dms_to_decimal(((33, 1), (52, 1), (0, 1)), "S") < 0
    assert gps.dms_to_decimal(((70, 1), (39, 1), (0, 1)), "W") < 0
    assert gps.dms_to_decimal(((10, 1), (30, 1), (0, 1)), "s") == -(10.5)


def test_dms_to_decimal_invalid_inputs():
    assert gps.dms_to_decimal(((28, 1), (60, 1), (0, 1)), "N") is None
    assert gps.dms_to_decimal(((28, 1), (10, 1)), "N") is None
    assert gps.dms_to_decimal("28,36,50", "N") is None
    assert gps.dms_to_decimal(None, "N") is None
    assert gps.dms_to_decimal((("x", 1), (0, 1), (0, 1)), "N") is None


def test_format_dms_and_decimal():
    dms = gps.format_dms(((28, 1), (36, 1), (50, 1)), "N")
    assert dms == "28°36'50.0\" N"
    assert gps.format_dms(((0, 1),), "N") == ""
    assert gps.format_decimal(28.613889, "N", "S") == "28.613889° N"
    assert gps.format_decimal(-77.208889, "E", "W") == "77.208889° W"


def test_decimal_to_dms_round_trip():
    degrees, minutes, seconds = gps.decimal_to_dms(28.613889)
    assert degrees == 28
    assert minutes == 36
    assert 50 <= seconds < 51
    d, m, s = gps.decimal_to_dms(59.999999)
    assert d == 60 and m == 0 and s == 0


def test_build_geo_point_validation():
    assert gps.build_geo_point(91, 0) is None
    assert gps.build_geo_point(0, 181) is None
    assert gps.build_geo_point(0.0, 0.0) is None
    point = gps.build_geo_point(28.6139, 77.2089, altitude=216.0)
    assert point is not None
    assert point.coordinates == "28.613900° N, 77.208900° E"
    assert point.altitude == 216.0


def test_format_altitude_and_coordinates():
    assert gps.format_altitude(216, False) == "216.0 m"
    assert gps.format_altitude(12.5, True) == "-12.5 m"
    assert gps.format_coordinates(-33.8688, 151.2093) == "33.868800° S, 151.209300° E"
