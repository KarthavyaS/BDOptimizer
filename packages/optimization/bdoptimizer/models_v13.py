"""Versioned input union and corresponding plan schemas."""

from typing import Annotated

from pydantic import Field

from .large import LargeSchedule
from .pickup import PickupDelivery, TripPlan
from .recourse import Purchase, Recourse
from .roster import Roster, RosterPlan
from .scheduling import Schedule
from .stock import StockNetwork, StockPlan

Industrial = Annotated[
    LargeSchedule | PickupDelivery | Roster | StockNetwork | Recourse, Field(discriminator="task")
]
PLANS = {
    "large_schedule": Schedule,
    "pickup_delivery": TripPlan,
    "stock_network": StockPlan,
    "roster": RosterPlan,
    "recourse": Purchase,
}
