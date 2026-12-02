class PipelineError(Exception):
    """Base error for all pipeline failures."""


class TransientError(PipelineError):
    """Temporary failure. Safe to retry: timeouts, 429/5xx, worker restarts."""


class PermanentError(PipelineError):
    """Bad input or config. Retrying will not help: corrupt or unsupported audio, too long."""
