"""
Coded errors of date expressions.

A date expression can fail for reasons the user can act on (an unknown season,
a semester outside 1-2) and for reasons they cannot (an underlying calendar
library refusing a conversion). Both travel as a code plus parameters so an
application renders them in its reader's locale; the English ``message`` is a
developer hint, not a text to show.

Spec reference: #dating-system
"""

from typing import Any

#: Code carried by a failure no more precise reason has been attached to. It is
#: the net under the enumerated reasons: an expression that resolves to no
#: bounds is never reported as valid, even for a cause nobody listed.
UNRESOLVABLE = "dating.unresolvable"

#: Code for a ``date_details`` payload whose structure could not be read at all
#: — a missing key, a value of the wrong type, an unknown enumeration member.
MALFORMED = "dating.date_details.malformed"


class DatingError(ValueError):
    """A dating failure carrying a contract error code and its parameters.

    Subclasses ``ValueError`` so the computation paths that already narrow on
    it keep working; ``str(exc)`` yields the English hint.
    """

    def __init__(self, code: str, params: dict[str, Any] | None = None, message: str | None = None) -> None:
        self.code = code
        self.params: dict[str, Any] = params or {}
        self.message = message or code
        super().__init__(self.message)
