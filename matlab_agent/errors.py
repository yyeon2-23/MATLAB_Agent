class LocalError(RuntimeError):
    def __init__(self,kind,message):
        self.kind=kind
        super().__init__(message)
