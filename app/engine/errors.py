"""The engine's errors, shared by the ComfyUI server client (comfy.py) and our worker (worker.py)."""


class EngineError(Exception):
    pass


class Interrupted(EngineError):
    pass


class EngineDown(EngineError):
    """The worker (or the link to it) went away in the middle of the work - not an error of what it was given: the same
    scene may well be made by a fresh one. `twice`: it was already tried again (jobs.shoot) and went down again."""
    twice = False
