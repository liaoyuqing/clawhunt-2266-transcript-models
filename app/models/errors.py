'''Domain errors raised by the ORM layer.'''

from __future__ import annotations


class ImmutableFieldError(RuntimeError):
    '''Raised when code tries to overwrite a write-once column (raw_text).'''

    def __init__(self, field: str, model: str) -> None:
        self.field = field
        self.model = model
        super().__init__(
            f'{model}.{field} is immutable: the raw engine output is write-once, '
            'store corrected text in the editable text column instead'
        )
