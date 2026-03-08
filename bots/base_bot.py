from abc import ABC, abstractmethod


class BaseBot(ABC):
    """Abstract base class for meeting platform bots."""

    @abstractmethod
    def join(self, meeting_url: str) -> None:
        """Navigate to and join the meeting."""
        ...

    @abstractmethod
    def leave(self) -> None:
        """Leave or close the meeting."""
        ...

    @abstractmethod
    def is_meeting_active(self) -> bool:
        """Return True if the meeting is still in progress."""
        ...
