"""Render three opt-in v2 workers for a coordinated rollout."""
import argparse
import re
from pathlib import Path

import yaml

from scripts.render_backend import validate_image_reference

ROOT = Path(__file__).resolve().parents[1]


def render(image, other_node, output):
    validate_image_reference(image)
    if not re.fullmatch(r"[a-z0-9](?:[-a-z0-9.]*[a-z0-9])?", other_node) or other_node == "cloud3":
        raise ValueError("other node must be a distinct Kubernetes hostname")
    output = Path(output).resolve()
    if output == ROOT or ROOT in output.parents:
        raise ValueError("Render outside the repository")
    if output.exists() and any(output.iterdir()):
        raise ValueError("Output directory must be empty")
    pilot = yaml.safe_load((ROOT / "k8s/worker/cloud3-pilot.yaml").read_text())
    deployments = []
    for role, node in (("plot", "cloud3"), ("character-dialogue", other_node),
                       ("continuity", "cloud3")):
        # Reload to avoid sharing nested dictionaries between deployments.
        resource = yaml.safe_load(yaml.safe_dump(pilot))
        name = f"story-worker-v2-{role}"
        resource["metadata"]["name"] = name
        spec = resource["spec"]
        spec["replicas"] = 1
        spec["selector"]["matchLabels"]["app"] = name
        template = spec["template"]
        template["metadata"]["labels"]["app"] = name
        pod = template["spec"]
        pod["nodeSelector"]["kubernetes.io/hostname"] = node
        pod["securityContext"]["fsGroup"] = 10001
        pod["volumes"] = [{"name": "state", "emptyDir": {"sizeLimit": "32Mi"}}]
        container = pod["containers"][0]
        container["image"] = image
        wire_role = role.replace("-", "_")
        container["env"].extend([
            {"name": "WORKFLOW", "value": "three-role-v2"},
            {"name": "WORKER_CAPABILITIES", "value": f"contribute:{wire_role},synthesize,review:candidate"},
            {"name": "WORKER_STATE_DIR", "value": "/state"},
        ])
        container["volumeMounts"] = [{"name": "state", "mountPath": "/state"}]
        deployments.append(resource)
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    output.joinpath("workers.yaml").write_text(yaml.safe_dump_all(deployments, sort_keys=False))
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--other-node", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        output = render(args.image, args.other_node, args.output)
    except ValueError as error:
        parser.error(str(error))
    print(f"Rendered workers to {output}; coordinate before applying.")


if __name__ == "__main__":
    main()
