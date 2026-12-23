"""Pure decisions used by the server and translated into Lean by proof/check.py.

Inputs are booleans and nonnegative integers. A claim is a committed, live
session and quota reservation, not just the presence of a cookie.
"""

SESSION_SECONDS = 43200


def can_register(answer_ok: bool, fresh_name: bool) -> bool:
    return answer_ok and fresh_name


def can_login(known: bool, password_ok: bool) -> bool:
    return known and password_ok


def live(found: bool, now: int, expires: int) -> bool:
    return found and now < expires


def quota_ok(same_day: bool, used: int, limit: int) -> bool:
    return not same_day or used < limit


def next_use(same_day: bool, used: int) -> int:
    return used + 1 if same_day else 1


def permit(public_mode: bool, generate: bool, claimed: bool) -> bool:
    return not generate or not public_mode or claimed
