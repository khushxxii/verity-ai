class IngestionError(Exception):
    """A document cannot be processed, and trying again would not help.

    `message` is shown to the user, so it says what is wrong and what to do about it.
    """

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message
