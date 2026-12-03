"""Synthetic queue/clock demonstration; no database, Kubernetes or inference."""
from dataclasses import asdict
import json

from story_api.scaling_policy import ScalingConfig, ScalingState, QueueStats, decide


def main():
    config = ScalingConfig(cooldown=30)
    state = ScalingState(last_change=0)
    current = 1
    result = []
    for now, queue in [(0, QueueStats(0, 0, 0, 0)), (30, QueueStats(10, 0, 0, 10)),
                       (40, QueueStats(0, 1, 0, 0)), (50, QueueStats(0, 0, 0, 0)),
                       (60, QueueStats(0, 0, 0, 0)), (80, QueueStats(0, 0, 0, 0))]:
        decision = decide(config, state, queue, current, current, now)
        result.append({"seconds": now, "queue": asdict(queue), "current": current,
                       "desired": decision.replicas, "reason": decision.reason})
        if decision.replicas != current:
            current = decision.replicas
            state.applied(current, now)
    print(json.dumps({"scope": "synthetic queue and simulated successful replica changes only",
                      "config": asdict(config), "samples": result}, indent=2))


if __name__ == "__main__":
    main()
