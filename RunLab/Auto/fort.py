"""Runner-compatible pure planner. Importing this module never dispatches inputs."""
if __package__:
    from .fort06 import OBSERVE, through as plan
else:
    from fort06 import OBSERVE, through as plan

__all__ = ["OBSERVE", "plan"]
