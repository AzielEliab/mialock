"""SEC-050: explicit zero geo_confidence is maximum uncertainty.

Missing confidence uses the documented default (0.5). An explicit 0.0 must
not be replaced by that default. Values outside [0, 1] are refused.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from mialock.models import EventPin
from mialock.uncertainty import invert_geo_confidence, pin_ellipse_axes, pin_has_uncertainty

# Documented default on EventPin.geo_confidence and in the ellipse resolver.
DOCUMENTED_DEFAULT = 0.5


def _pin(**overrides: object) -> SimpleNamespace:
    base: dict[str, object] = {
        "lat": 41.88,
        "lon": -87.63,
        "duration_seconds": 3600,
        "jurisdiction": "US-IL",
        "uncertainty_bearing_deg": 15.0,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def _case_pin(pin_id: str, **extra: object) -> EventPin:
    raw: dict[str, object] = {
        "pin_id": pin_id,
        "subject_id": "s",
        "lat": 41.0,
        "lon": -87.0,
        "start_at": "2026-01-01T10:00:00+00:00",
        "end_at": "2026-01-01T11:00:00+00:00",
        "event_class": "sighting",
        "jurisdiction": "US-IL",
    }
    raw.update(extra)
    return EventPin.from_dict(raw)


def test_explicit_zero_confidence_is_maximum_uncertainty():
    majors = {
        conf: pin_ellipse_axes(_pin(geo_confidence=conf))[0]
        for conf in (0.0, 0.25, DOCUMENTED_DEFAULT, 0.75, 1.0)
    }
    assert majors[0.0] == max(majors.values())
    assert majors[0.0] > majors[DOCUMENTED_DEFAULT]
    assert majors[0.0] > majors[0.25]
    # Integer 0 is the same explicit zero JSON numbers often arrive as.
    assert pin_ellipse_axes(_pin(geo_confidence=0))[0] == majors[0.0]
    assert invert_geo_confidence(0.0) > invert_geo_confidence(DOCUMENTED_DEFAULT)
    assert "geo_confidence" in pin_ellipse_axes(_pin(geo_confidence=0.0))[3]
    assert pin_has_uncertainty(_pin(geo_confidence=0.0)) is True


def test_absent_confidence_uses_documented_default():
    default_major = pin_ellipse_axes(_pin(geo_confidence=DOCUMENTED_DEFAULT))[0]
    assert pin_ellipse_axes(_pin())[0] == default_major
    assert pin_ellipse_axes(_pin(geo_confidence=None))[0] == default_major

    zero = _case_pin("z", geo_confidence=0)
    half = _case_pin("h", geo_confidence=DOCUMENTED_DEFAULT)
    absent = _case_pin("a")
    assert zero.geo_confidence == 0.0
    assert absent.geo_confidence == DOCUMENTED_DEFAULT
    assert EventPin.__dataclass_fields__["geo_confidence"].default == DOCUMENTED_DEFAULT
    assert pin_ellipse_axes(zero)[0] > pin_ellipse_axes(half)[0]
    assert pin_ellipse_axes(absent)[0] == pin_ellipse_axes(half)[0]


def test_geo_confidence_outside_unit_interval_is_refused():
    for bad in (-0.01, 1.01, float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError):
            pin_ellipse_axes(_pin(geo_confidence=bad))
        with pytest.raises(ValueError):
            pin_has_uncertainty(_pin(geo_confidence=bad))
