"""Errors the CLI turns into friendly JSON rather than tracebacks."""


class DayFlowError(Exception):
    """Something the user (or the assistant on their behalf) can fix."""

    def __init__(self, message, hint=None):
        super().__init__(message)
        self.message = message
        self.hint = hint


class NeedsConfirmation(Exception):
    """The change is possible but the user has to choose first.

    The assistant should put `question` to the user, then re-run the command
    with whichever option they pick.
    """

    def __init__(self, question, options, details=None):
        super().__init__(question)
        self.question = question
        self.options = options
        self.details = details or {}
