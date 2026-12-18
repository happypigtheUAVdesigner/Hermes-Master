"""Unit conversions commonly used in aeronautical performance calculations."""

KNOTS_TO_MPS = 0.514444
FEET_TO_METERS = 0.3048


def knots_to_mps(knots):
    """Convert airspeed from knots to meters per second."""
    return knots * KNOTS_TO_MPS


def mps_to_knots(mps):
    """Convert airspeed from meters per second to knots."""
    return mps / KNOTS_TO_MPS


def feet_to_meters(feet):
    """Convert altitude from feet to meters."""
    return feet * FEET_TO_METERS


def meters_to_feet(meters):
    """Convert altitude from meters to feet."""
    return meters / FEET_TO_METERS
