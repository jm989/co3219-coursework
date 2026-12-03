"""Packaging policy and migration-tool tests; no image/cluster claim."""
import os
from pathlib import Path
import subprocess
import sys

import psycopg
from psycopg import sql
import pytest
import yaml

ROOT=Path(__file__).resolve().parents[2]


def migration_env(postgres,password):
    return postgres["env"] | {"PGUSER":postgres["admin"]["user"],"PGPASSWORD":"", "STORY_RUNTIME_PASSWORD":password,
        "PATH":os.environ.get("POSTGRES_BIN","/opt/homebrew/opt/postgresql@17/bin")+os.pathsep+os.environ["PATH"],
        "MIGRATIONS_DIR":str(ROOT/"migrations"),"BOOTSTRAP_FILE":str(ROOT/"scripts/bootstrap_runtime_role.sql")}


def migrate(postgres,password):
    return subprocess.run(["sh",str(ROOT/"k8s/backend/migrate.sh")],env=migration_env(postgres,password),
                          capture_output=True,text=True,timeout=30)


def test_migration_provisions_missing_password_and_replays_without_rotation(postgres,admin):
    password=postgres["env"]["PGPASSWORD"]
    # Exercise the actual Job script and psql interpolation with a quoted secret.
    special=password+"'\\quoted"
    admin.execute("ALTER ROLE story_app PASSWORD NULL")
    try:
        first=migrate(postgres,special)
        assert first.returncode==0,first.stderr
        second=migrate(postgres,special)
        assert second.returncode==0,second.stderr
        assert special not in first.stdout+first.stderr+second.stdout+second.stderr
        config=postgres["admin"] | {"user":"story_app","password":special}
        with psycopg.connect(**config) as db:
            assert db.execute("SELECT current_user").fetchone()[0]=="story_app"
        digest=admin.execute("SELECT rolpassword FROM pg_authid WHERE rolname='story_app'").fetchone()[0]
        wrong=migrate(postgres,"unmatched-fixture-secret")
        assert wrong.returncode!=0
        assert "unmatched-fixture-secret" not in wrong.stdout+wrong.stderr
        assert admin.execute("SELECT rolpassword FROM pg_authid WHERE rolname='story_app'").fetchone()[0]==digest
        assert admin.execute("SELECT count(*) FROM storytelling.schema_migrations").fetchone()[0]==len(list((ROOT/"migrations").glob("[0-9]*.sql")))
    finally:
        admin.execute(sql.SQL("ALTER ROLE story_app PASSWORD {} ").format(sql.Literal(password)))


def test_readiness_command_uses_runtime_and_sanitizes_outage(postgres):
    command=[sys.executable,"-m","story_api.readiness"]
    env=postgres["env"] | {"PYTHONPATH":str(ROOT)}
    good=subprocess.run(command,env=env,cwd=ROOT,capture_output=True,text=True,timeout=10)
    assert good.returncode==0,good.stderr
    for override in [{"PGHOST":"/tmp/co3219-no-db"},{"PGUSER":postgres["admin"]["user"]}]:
        bad=subprocess.run(command,env=env|override,cwd=ROOT,capture_output=True,text=True,timeout=10)
        assert bad.returncode==1
        assert postgres["env"]["PGPASSWORD"] not in bad.stderr
        assert "readiness unavailable" in bad.stderr


def test_runtime_manifests_keep_admin_credentials_and_external_access_out():
    docs=list(yaml.safe_load_all((ROOT/"k8s/backend/runtime.yaml").read_text()))
    by_name={x["metadata"]["name"]:x for x in docs if x["kind"]!="Service"}
    assert {x["kind"] for x in docs}=={"ConfigMap","Deployment","Service"}
    assert all(x["metadata"]["namespace"]=="storytelling" for x in docs)
    config=by_name["story-api-config"]["data"]
    assert config["PGHOST"]=="postgres.storytelling.svc.cluster.local" and config["PGUSER"]=="story_app"
    for name in ["story-api","story-coordinator"]:
        deployment=by_name[name]
        assert deployment["spec"]["replicas"]==1
        pod=deployment["spec"]["template"]["spec"]
        assert pod["nodeSelector"]["kubernetes.io/hostname"]=="cloud1"
        assert pod["automountServiceAccountToken"] is False
        assert pod["securityContext"]["runAsUser"]!=0 and pod["securityContext"]["runAsNonRoot"]
        container=pod["containers"][0]
        assert container["imagePullPolicy"]=="Never" # manual-import proposal, not accidental Docker Hub pull
        assert container["securityContext"]["readOnlyRootFilesystem"]
        assert container["securityContext"]["allowPrivilegeEscalation"] is False
        assert container["securityContext"]["capabilities"]["drop"]==["ALL"]
        assert container["resources"]["requests"] and container["resources"]["limits"]
        assert container["env"]==[{"name":"PGPASSWORD","valueFrom":{"secretKeyRef":{"name":"story-api-database","key":"PGPASSWORD"}}}]
        assert "hostPort" not in str(container) and "hostNetwork" not in pod
    service=next(x for x in docs if x["kind"]=="Service")["spec"]
    assert service["type"]=="ClusterIP" and service["selector"]=={"app":"story-api"}
    assert all("nodePort" not in port for port in service["ports"])
    api=by_name["story-api"]["spec"]["template"]["spec"]["containers"][0]
    assert api["livenessProbe"]["httpGet"]["path"]=="/health"
    assert api["readinessProbe"]["httpGet"]["path"]=="/ready"
    coordinator=by_name["story-coordinator"]["spec"]["template"]["spec"]["containers"][0]
    assert coordinator["command"]==["python","-m","story_api.coordinator"]
    assert coordinator["readinessProbe"]["exec"]["command"]==["python","-m","story_api.readiness"]


def test_migration_job_is_separate_and_fail_closed():
    job=yaml.safe_load((ROOT/"k8s/backend/migration-job.yaml").read_text())
    assert job["kind"]=="Job" and job["spec"]["backoffLimit"]==0
    pod=job["spec"]["template"]["spec"]
    assert pod["restartPolicy"]=="Never" and pod["automountServiceAccountToken"] is False
    container=pod["containers"][0]
    assert container["image"]=="postgres:17-bookworm"
    assert container["command"]==["/bin/sh","/migration-tools/migrate.sh"]
    secrets={item["name"]:item["valueFrom"]["secretKeyRef"] for item in container["env"] if "valueFrom" in item}
    assert secrets=={"PGPASSWORD":{"name":"postgres-credentials","key":"POSTGRES_PASSWORD"},
                     "STORY_RUNTIME_PASSWORD":{"name":"story-api-database","key":"PGPASSWORD"}}
    assert all("persistentVolumeClaim" not in v for v in pod["volumes"])


def test_renderer_uses_verified_tag_and_only_nonsecret_sources(tmp_path):
    from scripts.render_backend import render
    destination=tmp_path/"rendered"
    render("co3219-story-api:git-fixture",destination)
    runtime=list(yaml.safe_load_all((destination/"runtime.yaml").read_text()))
    for item in runtime:
        if item["kind"]=="Deployment":
            assert item["spec"]["template"]["spec"]["containers"][0]["image"]=="co3219-story-api:git-fixture"
    configs=list(yaml.safe_load_all((destination/"migration-configmaps.yaml").read_text()))
    assert all(item["kind"]=="ConfigMap" for item in configs)
    assert configs[0]["data"]=={p.name:p.read_text() for p in sorted((ROOT/"migrations").glob("[0-9]*.sql"))}
    assert set(configs[1]["data"])=={"bootstrap_runtime_role.sql","migrate.sh"}
    with pytest.raises(ValueError):
        render("co3219-story-api:git-fixture",destination)
    for image in ["co3219-story-api:unbuilt","co3219-story-api:latest","no-tag"]:
        with pytest.raises(ValueError):
            render(image,tmp_path/"not-written")
    with pytest.raises(ValueError):
        render("co3219-story-api:git-fixture",ROOT/"generated-do-not-create")


@pytest.mark.parametrize("image",[
    "registry.example:5000/co3219-story-api",
    "co3219-story-api:",
    "registry.example:5000/",
    "co3219-story-api@sha256:123",
    "co3219-story-api@sha256:"+"z"*64,
    "co3219-story-api:latest",
    "co3219-story-api:good tag",
])
def test_renderer_rejects_registry_ports_empty_tags_and_bad_digests(tmp_path,image):
    from scripts.render_backend import render
    destination=tmp_path/"must-not-render"
    with pytest.raises(ValueError):
        render(image,destination)
    assert not destination.exists()


@pytest.mark.parametrize("image",[
    "registry.example:5000/co3219-story-api:git-fixture",
    "registry.example:5000/team/co3219-story-api@sha256:"+"a"*64,
    "co3219-story-api@sha256:"+"1"*64,
    "co3219-story-api:git-fixture@sha256:"+"b"*64,
])
def test_renderer_accepts_explicit_tags_and_full_digests(tmp_path,image):
    from scripts.render_backend import render
    destination=tmp_path/"rendered"
    render(image,destination)
    resources=list(yaml.safe_load_all((destination/"runtime.yaml").read_text()))
    assert all(container["image"]==image for resource in resources if resource["kind"]=="Deployment"
               for container in resource["spec"]["template"]["spec"]["containers"])
