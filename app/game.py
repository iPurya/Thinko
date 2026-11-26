"""Game logic: scoring now, the game loop is added later."""


def calculate_points(is_correct: bool, elapsed: float, time_limit: float) -> int:
    """Points for one answer: 1000 for an instant correct answer, down to 500 at the buzzer.

    A wrong (or missing) answer is worth 0 points.
    """
    if not is_correct:
        return 0
    # Keep the elapsed time inside [0, time_limit] so the score stays in [500, 1000].
    elapsed = min(max(elapsed, 0.0), time_limit)
    return round(1000 - 500 * elapsed / time_limit)
