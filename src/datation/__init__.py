"""
Date expressions as archives and family histories write them, and their bounds.

An expression (``DateDetails``) is one or more dates (``DateComponent``) bound by
a relationship; ``DateService`` resolves it to the earliest and the latest
instant it denotes, as ``Moment`` values; ``catalog`` lists what an entry form
offers. A failure is a ``DatingError`` carrying a stable code.

Spec reference: #dating-system
"""

from datation.errors import DatingError
from datation.model import DateComponent, DateDetails
from datation.moment import Moment
from datation.service import DateService

__version__ = "0.1.0"

__all__ = ["DateComponent", "DateDetails", "DateService", "DatingError", "Moment", "__version__"]
