"""Simplified US Hours-of-Service: 30-min break after 8 h driving,
10-h rest after 11 h driving. Converts driving time into elapsed trip time."""
BREAK_AFTER_S = 8 * 3600
BREAK_S = 30 * 60
SHIFT_S = 11 * 3600
REST_S = 10 * 3600


def elapsed(drive_s, enabled=True):
    if not enabled or drive_s <= 0:
        return max(0.0, drive_s)
    shifts = int(drive_s // SHIFT_S)
    if shifts and drive_s == shifts * SHIFT_S:
        shifts -= 1  # arriving exactly at the end of a shift: rest not taken yet
    in_shift = drive_s - shifts * SHIFT_S
    extra = shifts * (BREAK_S + REST_S)
    if in_shift > BREAK_AFTER_S:
        extra += BREAK_S
    return drive_s + extra


def stops(total_drive_s, enabled=True):
    """[(drive_s, kind, duration_s)] for every break or rest before arrival."""
    if not enabled:
        return []
    out, shift_start = [], 0.0
    while True:
        brk = shift_start + BREAK_AFTER_S
        if brk >= total_drive_s:
            break
        out.append((brk, "break", BREAK_S))
        end = shift_start + SHIFT_S
        if end >= total_drive_s:
            break
        out.append((end, "rest", REST_S))
        shift_start = end
    return out
