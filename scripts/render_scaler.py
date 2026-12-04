"""Render one named-target scaler locally. Does not access Kubernetes or secrets."""
import argparse
from pathlib import Path

import yaml

from scripts.render_backend import validate_image_reference
from story_api.scaler import target_name
from story_api.scaling_policy import ScalingConfig

ROOT = Path(__file__).resolve().parents[1]


def render(image, target, output, *, minimum=1, maximum=2, interval=10, cooldown=60, workflow="v1"):
    validate_image_reference(image)
    target_name(target)
    ScalingConfig(minimum, maximum, cooldown=cooldown)
    if workflow not in ("v1", "three-role-v2"):
        raise ValueError("Unsupported workflow")
    if workflow == "three-role-v2" and (minimum, maximum) != (1, 2):
        raise ValueError("V2 plot pool requires bounds 1..2")
    if not 5 <= interval <= 60:
        raise ValueError("Sample interval must be between 5 and 60 seconds")
    output = Path(output).resolve()
    if output == ROOT or ROOT in output.parents:
        raise ValueError("Render outside the repository")
    if output.exists() and any(output.iterdir()):
        raise ValueError("Output directory must be empty")
    docs = list(yaml.safe_load_all((ROOT / "k8s/scaler/template.yaml").read_text()))
    for resource in docs:
        if resource["kind"] == "Role":
            for rule in resource["rules"]:
                rule["resourceNames"] = [target]
        if resource["kind"] == "Deployment":
            container = resource["spec"]["template"]["spec"]["containers"][0]
            container["image"] = image
            # Observe mode is the rendered default. Enabling apply is an operator action.
            container["args"] = ["--target", target, "--min-replicas", str(minimum),
                                 "--max-replicas", str(maximum), "--interval", str(interval),
                                 "--cooldown", str(cooldown)]
            if workflow == "three-role-v2":
                container["args"] += ["--workflow", workflow]
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    output.joinpath("scaler.yaml").write_text(yaml.safe_dump_all(docs, sort_keys=False))
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument("--workflow", choices=["v1", "three-role-v2"], default="v1")
    parser.add_argument("--output", required=True)
    parser.add_argument("--min-replicas", type=int, required=True)
    parser.add_argument("--max-replicas", type=int, required=True)
    parser.add_argument("--interval", type=float, default=10)
    parser.add_argument("--cooldown", type=float, default=60)
    args = parser.parse_args()
    try:
        output = render(args.image, args.target, args.output, minimum=args.min_replicas,
                        maximum=args.max_replicas, interval=args.interval, cooldown=args.cooldown, workflow=args.workflow)
    except ValueError as error:
        parser.error(str(error))
    print(f"Rendered observe-only scaler to {output}; agree target, build/import and coordinate before apply.")


if __name__ == "__main__":
    main()
