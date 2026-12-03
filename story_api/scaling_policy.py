"""Bounded decisions for one pool of workers advertising propose and review."""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class ScalingConfig:
    minimum: int = 1
    maximum: int = 2
    tasks_per_worker: int = 1
    cooldown: float = 60
    oldest_threshold: float = 30

    def __post_init__(self):
        if not (1 <= self.minimum <= self.maximum <= 8) or self.maximum < 2:
            raise ValueError("Require 1 <= minimum <= maximum <= 8 and maximum >= 2")
        if self.tasks_per_worker < 1:
            raise ValueError("tasks_per_worker must be positive")
        if (not math.isfinite(self.cooldown) or self.cooldown < 5
                or not math.isfinite(self.oldest_threshold) or self.oldest_threshold < 1):
            raise ValueError("Cooldown must be >= 5 seconds and oldest threshold >= 1")


@dataclass(frozen=True)
class QueueStats:
    pending: int
    leased: int
    pending_reviews: int
    oldest_seconds: float

    def __post_init__(self):
        if (min(self.pending, self.leased, self.pending_reviews) < 0
                or self.pending_reviews > self.pending
                or not math.isfinite(self.oldest_seconds) or self.oldest_seconds < 0):
            raise ValueError("Invalid queue sample")


@dataclass
class ScalingState:
    last_change: float
    idle_since: float | None = None
    previous_replicas: int | None = None

    def applied(self, replicas, now):
        self.previous_replicas = replicas
        self.last_change = now
        self.idle_since = None


@dataclass(frozen=True)
class Decision:
    replicas: int
    reason: str


def decide(config, state, queue, current, available, now, *, settled=True):
    if current < 0 or current > config.maximum or available < 0:
        raise ValueError("Observed replicas outside configured bounds")
    if state.previous_replicas is not None and current != state.previous_replicas:
        # A manual controller/operator change starts a fresh cooldown.
        state.applied(current, now)
    state.previous_replicas = current
    if queue.pending or queue.leased:
        state.idle_since = None
    elif state.idle_since is None:
        state.idle_since = now
    if now < state.last_change or now - state.last_change < config.cooldown:
        return Decision(current, "cooldown")
    if not settled:
        return Decision(current, "rollout_unsettled")
    if current < config.minimum:
        if available < current:
            return Decision(current, "capacity_unready")
        return Decision(config.minimum, "minimum")
    if queue.pending:
        desired = max(config.minimum, math.ceil((queue.pending + queue.leased) / config.tasks_per_worker))
        if queue.pending_reviews:
            # The existing worker cannot review a proposal under its own identity.
            desired = max(2, desired)
        if queue.oldest_seconds >= config.oldest_threshold:
            desired = max(desired, current + 1)
        desired = min(config.maximum, desired)
        if desired > current and available < current:
            return Decision(current, "capacity_unready")
        if desired > current:
            return Decision(desired, "pending_work")
        return Decision(current, "bounded_busy")
    if queue.leased:
        return Decision(current, "active_leases")
    if now - state.idle_since < config.cooldown:
        return Decision(current, "idle_stabilization")
    return Decision(config.minimum, "idle" if current != config.minimum else "at_minimum")
