"""Render deployment templates/SQL ConfigMaps locally; never connects to Kubernetes."""
import argparse
from pathlib import Path
import re
import yaml

ROOT=Path(__file__).resolve().parents[1]


def validate_image_reference(image):
    """Require a version on the final path component, not a registry port."""
    if not image or any(c.isspace() for c in image) or image.count("@") > 1:
        raise ValueError("Supply a concrete image tag or sha256 digest")
    reference, separator, digest = image.partition("@")
    if separator and not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError("Image digest must be sha256 followed by 64 lowercase hex characters")
    component = reference.rsplit("/",1)[-1]
    repository, colon, tag = component.partition(":")
    if not re.fullmatch(r"[a-z0-9]+(?:(?:[._]|__|-+)[a-z0-9]+)*", repository):
        raise ValueError("Image repository component is invalid")
    if colon:
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", tag) or tag.lower() in {"unbuilt","latest"}:
            raise ValueError("Supply a nonempty version tag other than unbuilt/latest")
    elif not separator:
        raise ValueError("Supply an explicit image tag or digest; a registry port is not a tag")
    if reference.startswith("/") or "//" in reference:
        raise ValueError("Image repository path is invalid")


def render(image,output):
    validate_image_reference(image)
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
