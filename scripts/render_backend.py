"""Render deployment templates/SQL ConfigMaps locally; never connects to Kubernetes."""
import argparse
from pathlib import Path
import yaml

ROOT=Path(__file__).resolve().parents[1]


def render(image,output):
    if not image or ":" not in image or image.endswith((":unbuilt",":latest")):
        raise ValueError("Supply an explicit verified image tag or digest, not unbuilt/latest")
    output=Path(output).resolve()
    if output==ROOT or ROOT in output.parents:
        raise ValueError("Render outside the Git repository")
    if output.exists() and any(output.iterdir()):
        raise ValueError("Output directory must be empty")
    output.mkdir(parents=True,exist_ok=True,mode=0o700)
    runtime=list(yaml.safe_load_all((ROOT/"k8s/backend/runtime.yaml").read_text()))
    for resource in runtime:
        if resource["kind"]=="Deployment":
            for container in resource["spec"]["template"]["spec"]["containers"]:
                container["image"]=image
    output.joinpath("runtime.yaml").write_text(yaml.safe_dump_all(runtime,sort_keys=False))
    output.joinpath("migration-job.yaml").write_text((ROOT/"k8s/backend/migration-job.yaml").read_text())
    def config(name,data):
        return {"apiVersion":"v1","kind":"ConfigMap","metadata":{"name":name,"namespace":"storytelling"},"data":data}
    migrations={p.name:p.read_text() for p in sorted((ROOT/"migrations").glob("[0-9]*.sql"))}
    tools={"bootstrap_runtime_role.sql":(ROOT/"scripts/bootstrap_runtime_role.sql").read_text(),
           "migrate.sh":(ROOT/"k8s/backend/migrate.sh").read_text()}
    configs=[config("story-api-migrations",migrations),config("story-api-migration-tools",tools)]
    output.joinpath("migration-configmaps.yaml").write_text(yaml.safe_dump_all(configs,sort_keys=False))
    return output


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image",required=True)
    parser.add_argument("--output",required=True)
    args=parser.parse_args()
    try:
        output=render(args.image,args.output)
    except ValueError as error:
        parser.error(str(error))
    print(f"Rendered local templates to {output}; build/import, backup and coordinated apply are still required.")


if __name__=="__main__":
    main()
