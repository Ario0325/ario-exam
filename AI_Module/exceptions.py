"""Errors the AI layer raises, each carrying a message a teacher can act on."""


class AIError(Exception):
    """A failed AI operation with a stable machine code and a Persian message.

    ``retry_after`` is the provider's requested wait in seconds (0 when the
    failure is permanent) and ``detail`` is for server logs only — it is never
    shown to the user and never contains the API key.
    """

    def __init__(self, code, user_message, *, retry_after=0, detail=""):
        super().__init__(user_message)
        self.code = code
        self.user_message = user_message
        self.retry_after = int(retry_after or 0)
        self.detail = str(detail or "")[:300]
