"""Small display helpers shared by the RichyOS tools (no Qt, no heavy imports)."""
_UNITS = ("B", "KB", "MB", "GB", "TB", "PB")


def fmt_bytes(n: float) -> str:
    n = max(float(n), 0.0)
    if n < 1024:
        return f"{int(n)} B"
    for unit in _UNITS[1:]:
        n /= 1024.0
        if n < 1024 or unit == _UNITS[-1]:
            return f"{n:.1f} {unit}"
    return f"{n:.1f} {_UNITS[-1]}"
