"""Offline checks for the coordinated v2 worker deployment renderer."""
import tempfile
import unittest
from pathlib import Path

import yaml

from scripts.render_v2_workers import ROOT, render


class WorkerRolloutTests(unittest.TestCase):
    def test_roles_placement_and_restart_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "rendered"
            render("registry.example/worker:git-123", "cloud1", target)
            docs = list(yaml.safe_load_all((target / "workers.yaml").read_text()))
        self.assertEqual(len(docs), 3)
        for doc, role, node in zip(docs, ("plot", "character_dialogue", "continuity"),
                                   ("cloud3", "cloud1", "cloud3")):
            spec = doc["spec"]
            pod = spec["template"]["spec"]
            container = pod["containers"][0]
            env = {entry["name"]: entry for entry in container["env"]}
            self.assertEqual(spec["replicas"], 1)
            self.assertEqual(pod["nodeSelector"]["kubernetes.io/hostname"], node)
            self.assertEqual(env["WORKER_ID"]["valueFrom"]["fieldRef"]["fieldPath"], "metadata.uid")
            self.assertEqual(env["WORKFLOW"]["value"], "three-role-v2")
            self.assertEqual(set(env["WORKER_CAPABILITIES"]["value"].split(",")),
                             {f"contribute:{role}", "synthesize", "review:candidate"})
            self.assertEqual(env["WORKER_STATE_DIR"]["value"], "/state")
            self.assertEqual(pod["securityContext"]["fsGroup"], 10001)
            self.assertEqual(pod["securityContext"]["runAsUser"], 10001)
            self.assertEqual(pod["volumes"][0]["emptyDir"]["sizeLimit"], "32Mi")
            self.assertEqual(container["volumeMounts"][0]["mountPath"], "/state")
            self.assertTrue(container["securityContext"]["readOnlyRootFilesystem"])
            self.assertFalse(container["securityContext"]["allowPrivilegeEscalation"])
            self.assertEqual(container["image"], "registry.example/worker:git-123")
            self.assertEqual(container["imagePullPolicy"], "Never")
            self.assertIn("memory", container["resources"]["limits"])
            self.assertEqual(spec["selector"]["matchLabels"]["app"],
                             spec["template"]["metadata"]["labels"]["app"])

    def test_rejects_invalid_inputs_and_existing_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            for image in ("", "worker", "worker:", "worker@sha256:bad"):
                with self.subTest(image=image), self.assertRaises(ValueError):
                    render(image, "cloud1", path / "unused")
            for node in ("cloud3", "Cloud1", "../cloud1", "", "-bad"):
                with self.subTest(node=node), self.assertRaises(ValueError):
                    render("worker:tag", node, path / "unused")
            (path / "occupied").mkdir()
            (path / "occupied" / "keep").write_text("preserve")
            with self.assertRaises(ValueError):
                render("worker:tag", "cloud1", path / "occupied")
            self.assertEqual((path / "occupied" / "keep").read_text(), "preserve")
            with self.assertRaises(ValueError):
                render("worker:tag", "cloud1", ROOT / "rendered")


if __name__ == "__main__":
    unittest.main()
