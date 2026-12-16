"""Scene-independent constants for the fixed-radius demand renderer."""
from compiler.engine import circle_insets

RADIUS = 8
INSETS = tuple(circle_insets(RADIUS))
MAX_LEFT_STEP = max(a - b for a, b in zip(INSETS, INSETS[1:]))
PENDING_CAPACITY = 16
