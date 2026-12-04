'''Application services: timeline validation and revision bookkeeping.'''

from app.services.timeline import (
    MAX_ADJACENT_OVERLAP_MS,
    TimelineIssue,
    TimelineReport,
    validate_timeline,
    validate_timeline_or_raise,
)

__all__ = [
    'MAX_ADJACENT_OVERLAP_MS',
    'TimelineIssue',
    'TimelineReport',
    'validate_timeline',
    'validate_timeline_or_raise',
]
