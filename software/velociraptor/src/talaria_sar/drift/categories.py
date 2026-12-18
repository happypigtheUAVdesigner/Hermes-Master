"""Leeway object categories: what kind of thing is drifting.

"Leeway" is how much the WIND pushes a floating object through the water, on
top of the current carrying it along. It depends on how much of the object
sticks out of the water (catches wind) compared with how much is under water
(drags). A life raft sits high and is blown along fast. A person in the water
is almost entirely submerged and barely feels the wind.

The numbers come from field experiments (people, rafts and boats were put in
the sea and tracked) collected by the US Coast Guard: Allen & Plourde (1999),
"Review of Leeway". OpenDrift ships them as a table of 85 object types in its
file ``OBJECTPROP.DAT``. We do NOT copy the numbers here: we only map a short
friendly name to OpenDrift's key for the same row, and OpenDrift supplies the
coefficients at run time.

To print the table with the live numbers from your installed OpenDrift:

    uv run python -m talaria_sar.drift.demo --list-categories
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class LeewayCategory(StrEnum):
    """Friendly names for the object types a SAR drone is most likely to look for."""

    PERSON_UNKNOWN = "person_unknown"
    PERSON_LIFEJACKET_UPRIGHT = "person_lifejacket_upright"
    PERSON_LIFEJACKET_SITTING = "person_lifejacket_sitting"
    PERSON_SURVIVAL_SUIT = "person_survival_suit"
    PERSON_SCUBA_SUIT = "person_scuba_suit"
    PERSON_FACE_DOWN = "person_face_down"
    LIFE_RAFT_DEEP_BALLAST = "life_raft_deep_ballast"
    LIFE_RAFT_SHALLOW_BALLAST = "life_raft_shallow_ballast"
    LIFE_RAFT_NO_BALLAST = "life_raft_no_ballast"
    SEA_KAYAK = "sea_kayak"
    SURFBOARD = "surfboard"
    SKIFF = "skiff"
    DRIFT_BUOY = "drift_buoy"


@dataclass(frozen=True)
class CategoryInfo:
    """One row of our friendly table."""

    category: LeewayCategory
    opendrift_key: str  # the OBJKEY column in OpenDrift's OBJECTPROP.DAT
    title: str  # short name for menus and map titles
    plain_english: str  # when to pick it, and how it behaves


# Short friendly name -> OpenDrift row. A unit test checks every key below
# against the installed OpenDrift table, so a typo or a renamed row is caught.
CATEGORIES: dict[LeewayCategory, CategoryInfo] = {
    info.category: info
    for info in [
        CategoryInfo(
            LeewayCategory.PERSON_UNKNOWN,
            "PIW-1",
            "Person in water, state unknown",
            "The default when you only know 'someone is in the water'. It is the average "
            "of all the person-in-water experiments, with the widest uncertainty of any "
            "person category. Also the right choice for a person WITHOUT a life jacket: "
            "the table has no separate 'no life jacket' row.",
        ),
        CategoryInfo(
            LeewayCategory.PERSON_LIFEJACKET_UPRIGHT,
            "PIW-2",
            "Person in a buoyancy vest, upright, conscious",
            "Wearing a vest-style flotation aid (US 'PFD type III', like a kayaking or "
            "sailing vest) and floating upright, awake. Only the head is above water, so "
            "this is the SLOWEST wind drift of the person categories: the current does "
            "nearly all the moving.",
        ),
        CategoryInfo(
            LeewayCategory.PERSON_LIFEJACKET_SITTING,
            "PIW-3",
            "Person in an offshore life jacket, sitting position",
            "Wearing a proper life jacket (US 'PFD type I or II', the bulky kind on ships "
            "and aircraft) that tips you onto your back with knees up. More of the body "
            "is near the surface, so the wind pushes harder than on an upright person.",
        ),
        CategoryInfo(
            LeewayCategory.PERSON_SURVIVAL_SUIT,
            "PIW-4",
            "Person in a survival suit, face up",
            "Wearing an immersion (survival) suit and floating flat on the back. The suit "
            "is buoyant and holds the whole body at the surface, so this is the fastest "
            "wind drift of the living-person categories, and it tends to slide off to "
            "one side of the wind direction.",
        ),
        CategoryInfo(
            LeewayCategory.PERSON_SCUBA_SUIT,
            "PIW-5",
            "Diver in a wetsuit, face up",
            "A scuba diver at the surface in a wetsuit, floating on the back. Sits low in "
            "the water: slow wind drift, slightly more than the upright vest wearer.",
        ),
        CategoryInfo(
            LeewayCategory.PERSON_FACE_DOWN,
            "PIW-6",
            "Person face down (unconscious or deceased)",
            "A body floating face down. Measured with dummies. It keeps moving at about "
            "0.1 m/s even in very light wind, so it drifts further than you might expect "
            "on calm days.",
        ),
        CategoryInfo(
            LeewayCategory.LIFE_RAFT_DEEP_BALLAST,
            "LIFE-RAFT-DB-10",
            "Life raft with deep ballast bags",
            "A modern inflatable life raft with large water-filled bags hanging underneath "
            "to stop it capsizing. This is the average over sizes and loads. The canopy "
            "catches wind: roughly 3 to 4 times faster than a person in the water.",
        ),
        CategoryInfo(
            LeewayCategory.LIFE_RAFT_SHALLOW_BALLAST,
            "LIFE-RAFT-SB-6",
            "Life raft with shallow ballast pockets and canopy",
            "An older or smaller raft with small ballast pockets. Less grip on the water "
            "than the deep-ballast type, and its behaviour is less certain.",
        ),
        CategoryInfo(
            LeewayCategory.LIFE_RAFT_NO_BALLAST,
            "LIFE-RAFT-NB-1",
            "Life raft with no ballast",
            "A raft with nothing hanging under it (some aviation and leisure rafts). It "
            "skates over the water: the FASTEST of the raft categories and the one that "
            "strays furthest sideways from the wind direction.",
        ),
        CategoryInfo(
            LeewayCategory.SEA_KAYAK,
            "PERSON-POWERED-VESSEL-1",
            "Sea kayak with a person on the aft deck",
            "A kayak with someone lying or sitting on the back of it, not paddling.",
        ),
        CategoryInfo(
            LeewayCategory.SURFBOARD,
            "PERSON-POWERED-VESSEL-2",
            "Surfboard with a person",
            "Someone lying on a surfboard or paddleboard, not paddling. About twice the "
            "wind drift of a person in the water.",
        ),
        CategoryInfo(
            LeewayCategory.SKIFF,
            "SKIFF-2",
            "Small open boat (V-hull skiff)",
            "A small open motor boat with a V-shaped hull and a dead engine. Drifts about "
            "as fast as a life raft.",
        ),
        CategoryInfo(
            LeewayCategory.DRIFT_BUOY,
            "SLDMB",
            "Datum marker buoy (current only)",
            "A buoy dropped by rescuers that is built to ignore the wind and follow the "
            "surface current. Zero leeway. Useful for testing, and for seeing where the "
            "current alone would take something.",
        ),
    ]
}


def opendrift_key(category: LeewayCategory | str) -> str:
    """Turn a friendly category (or a raw OpenDrift key) into the OpenDrift key.

    A raw key such as ``"LIFE-RAFT-DB-14"`` is passed through unchanged, so all
    85 OpenDrift object types stay available without being listed here.
    """
    if isinstance(category, LeewayCategory):
        return CATEGORIES[category].opendrift_key
    try:
        return CATEGORIES[LeewayCategory(category)].opendrift_key
    except ValueError:
        return str(category)


def category_title(category: LeewayCategory | str) -> str:
    """A short human-readable name, for map titles."""
    try:
        return CATEGORIES[LeewayCategory(category)].title
    except ValueError:
        return str(category)


def load_opendrift_table() -> dict[str, dict]:
    """Read OpenDrift's own object table. Returns {OBJKEY: properties}.

    Each entry has ``number`` (OpenDrift's object_type number), ``Description``
    and the nine leeway coefficients. Needs OpenDrift installed.
    """
    from opendrift.models.leeway import Leeway  # slow import, so only done on demand

    model = Leeway(loglevel=50)
    return {
        props["OBJKEY"]: {"number": number, **props} for number, props in model.leewayprop.items()
    }


def downwind_speed_mps(props: dict, wind_speed_mps: float) -> float:
    """Average speed THROUGH THE WATER, straight downwind, for one table row.

    OpenDrift's formula is a straight line fitted to the experiments:

        speed [cm/s] = DWSLOPE x wind [m/s] + DWOFFSET

    DWSLOPE is "percent of wind speed". The current is added on top of this.
    """
    return (props["DWSLOPE"] * wind_speed_mps + props["DWOFFSET"]) / 100.0


def print_category_table() -> None:
    """Print our friendly categories with OpenDrift's live coefficients."""
    table = load_opendrift_table()
    wind = 6.0  # m/s, a moderate breeze, just to give the numbers a feel
    print(f"Average downwind drift through the water in a {wind:.0f} m/s wind.")
    print("The current is added on top of this.\n")
    print(f"{'category':<28} {'OpenDrift key':<24} {'% of wind':>9} {'m/s':>6}  {'spread':>6}")
    for info in CATEGORIES.values():
        props = table[info.opendrift_key]
        print(
            f"{info.category.value:<28} {info.opendrift_key:<24} "
            f"{props['DWSLOPE']:>9.2f} {downwind_speed_mps(props, wind):>6.2f}  "
            f"{props['DWSTD'] / 100:>6.2f}"
        )
    print("\n'spread' is the scatter of the experiments around the fitted line, in m/s.")
    print(f"OpenDrift has {len(table)} object types in total. Any OBJKEY can be used directly.")
