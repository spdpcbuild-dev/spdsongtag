"""Deployment validation only: no Docker/registry calls or real service changes."""
import copy
import importlib.util
import json
import os
import sqlite3
import sys
import stat
import shutil
import subprocess
import pathlib
import tempfile
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("deploy_guard", ROOT / "scripts/deploy_local_dev.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def fixture():
    image = {"Config": {"Env":["PATH=/bin", "SPDTAG_PORT=8080"], "User":"spdtag","Entrypoint":None,"Cmd":["python","-m","spdsongtag"]}}
    container = {"Name":"/spdsongtag",
                 "Config":{"Env":["PATH=/bin", "SPDTAG_PORT=8080","SPDTAG_WRITE_ENABLED=true","SPDTAG_ALLOWED_HOSTS=fixture.example.test","SPDTAG_SECURE_COOKIE=true"], "User":"1000:1000","Entrypoint":None,"Cmd":["python","-m","spdsongtag"]},
                 "Mounts":[{"Type":"volume","Name":"test_data","Source":"/var/lib/docker/volumes/test_data/_data","Destination":"/data","RW":True},
                           {"Type":"bind","Source":"/test/music","Destination":"/music","RW":True}],
                 "HostConfig":{"PortBindings":{"8080/tcp":[{"HostIp":"127.0.0.1","HostPort":"18787"}]},"CapDrop":["ALL"],
                               "SecurityOpt":["no-new-privileges:true"],"RestartPolicy":{"Name":"unless-stopped","MaximumRetryCount":0}},
                 "NetworkSettings":{"Networks":{"test_default":{}}}}
    config = {"services":{"songtag":{"container_name":"spdsongtag",
                                    "environment":{"SPDTAG_WRITE_ENABLED":"true","SPDTAG_ALLOWED_HOSTS":"fixture.example.test","SPDTAG_SECURE_COOKIE":"true"},
                                    "user":"1000:1000","volumes":[{"type":"volume","source":"data","target":"/data"},
                                    {"type":"bind","source":"/test/music","target":"/music"}],
                                    "ports":[{"target":8080,"published":"18787","protocol":"tcp","host_ip":"127.0.0.1"}],
                                    "cap_drop":["ALL"],"security_opt":["no-new-privileges:true"],"restart":"unless-stopped",
                                    "networks":{"default":None}}},
              "networks":{"default":{"name":"test_default"}},"volumes":{"data":{"name":"test_data"}}}
    return config, container, image


class DeployGuardTests(unittest.TestCase):
    def test_only_verified_registry_image_no_local_build(self):
        sha="a"*40
        digest="sha256:"+"b"*64
        with patch.object(guard,"command",return_value=None) as cmd:
            with self.assertRaises(guard.DeploymentError):guard.prepare_image(sha,ROOT,None,digest)
            self.assertEqual(cmd.call_count,1)
            self.assertEqual(cmd.call_args.args[:3],("docker","pull",guard.REPOSITORY+"@"+digest))
        labels={"org.opencontainers.image.revision":"c"*40,"org.opencontainers.image.version":guard.VERSION}
        with patch.object(guard,"command",return_value="ok") as cmd, patch.object(guard,"image_inspect",return_value={"Config":{"Labels":labels},"Id":"fixture"}):
            with self.assertRaises(guard.DeploymentError):guard.prepare_image(sha,ROOT,None,digest)
            self.assertEqual(cmd.call_count,1)
        labels["org.opencontainers.image.revision"]=sha
        with patch.object(guard,"command",return_value="ok") as cmd, patch.object(guard,"image_inspect",return_value={"Config":{"Labels":labels},"Id":"fixture"}):
            self.assertEqual(guard.prepare_image(sha,ROOT,None,digest),("spdsongtag:beta-"+sha,"fixture"))
            self.assertEqual(cmd.call_count,2)

    def test_existing_stack_exact(self):
        config, container, image = fixture()
        self.assertEqual(guard.validate_compose(config,"songtag",container,image), config["services"]["songtag"])
        config["services"]["songtag"]["volumes"][1]["read_only"]=True
        container["Mounts"][1]["RW"]=False
        self.assertEqual(guard.validate_compose(config,"songtag",container,image), config["services"]["songtag"])

    def test_drift_blocks_before_mutation(self):
        for callback in (
                lambda s:s["environment"].update(SPDTAG_WRITE_ENABLED="false"),
                lambda s:s["environment"].update(SPDTAG_ALLOWED_HOSTS="localhost"),
                lambda s:s["environment"].pop("SPDTAG_SECURE_COOKIE"),
                lambda s:s["volumes"][0].update(source="different"),
                lambda s:s["volumes"][1].update(source="/test/different"),
                lambda s:s["volumes"][1].update(read_only=True),
                lambda s:s["ports"][0].update(published="80"),
                lambda s:s.update(user="0:0"),
                lambda s:s.update(network_mode="host")):
            config, container, image=fixture()
            callback(config["services"]["songtag"])
            with self.assertRaises((guard.DeploymentError, KeyError)):
                guard.validate_compose(config,"songtag",container,image)

    def test_actual_environment_overrides_stale_portainer_values(self):
        config, container, old_image = fixture()
        service = config["services"]["songtag"]
        # The source manifest lost its real Portainer UI variables.
        service["environment"] = {"SPDTAG_WRITE_ENABLED":"false", "STALE":"never-in-running-container"}
        service["env_file"] = ["stale.env"]
        container["Config"]["Env"] += ["SERVICE_SECRET=one$two \nthree", "EMPTY=", "TZ=Europe/Warsaw"]
        new_image = copy.deepcopy(old_image)
        new_image["Config"]["Env"] = ["PATH=/usr/bin", "SPDTAG_PORT=8080", "SPDTAG_DATA_DIR=/data"]
        # Only original non-environment settings are trusted at this stage.
        guard.validate_compose(config,"songtag",container,old_image,check_environment=False)
        pinned, expected = guard.preserved_environment(container,old_image,new_image,service)
        self.assertEqual(pinned["SPDTAG_WRITE_ENABLED"],"true")
        self.assertEqual(pinned["SERVICE_SECRET"],"one$two \nthree")
        self.assertEqual(pinned["EMPTY"],"")
        self.assertEqual(pinned["TZ"],"Europe/Warsaw")
        self.assertNotIn("STALE",pinned)
        self.assertNotIn("PATH",pinned)
        self.assertEqual(expected["PATH"],"/usr/bin")
        self.assertEqual(expected["SPDTAG_DATA_DIR"],"/data")
        resolved = copy.deepcopy(config)
        resolved["services"]["songtag"]["environment"] = pinned
        resolved["services"]["songtag"].pop("env_file")
        guard.validate_compose(resolved,"songtag",container,new_image,expected_environment=expected)
        resolved["services"]["songtag"]["environment"]["UNEXPECTED"]="inherited"
        with self.assertRaises(guard.DeploymentError):
            guard.validate_compose(resolved,"songtag",container,new_image,expected_environment=expected)

    def test_private_override_literal_dollars_and_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=pathlib.Path(tmp)/"override.yaml"
            guard.write_override(path,"songtag","spdsongtag:dev",{"SECRET":"$x \n${TOKEN}","EMPTY":""})
            text=path.read_text()
            self.assertTrue(text.startswith(guard.MARKER))
            self.assertIn("env_file: !reset []",text)
            self.assertIn("environment: !override",text)
            self.assertIn('"EMPTY": ""',text)
            self.assertIn(json.dumps("$$x \n$${TOKEN}"),text)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
            guard.write_override(path,"songtag","spdsongtag:rollback",{"SECRET":"preserved"})
            self.assertNotIn("TOKEN",path.read_text())
            self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)

    def test_ambiguous_or_unknown_environment_still_fails_closed(self):
        config, container, image=fixture()
        service=config["services"]["songtag"]
        new=copy.deepcopy(image)
        new["Config"]["Env"] += ["UNRECOGNIZED_DEFAULT=unexpected"]
        with self.assertRaises(guard.DeploymentError):
            guard.preserved_environment(container,image,new,service)
        container["Config"]["Env"] += ["SPDTAG_PORT=9999"]
        with self.assertRaises(guard.DeploymentError):
            guard.preserved_environment(container,image,image,service)

    def test_drift_other_than_environment_still_blocks_even_when_recovering(self):
        config, container, image=fixture()
        config["services"]["songtag"]["environment"]={}
        config["services"]["songtag"]["volumes"][1]["read_only"]=True
        with self.assertRaises(guard.DeploymentError):
            guard.validate_compose(config,"songtag",container,image,check_environment=False)

    def test_capability_and_security_spelling_equivalence(self):
        config, container, image=fixture()
        service=config["services"]["songtag"]
        container["HostConfig"]["CapDrop"]=["CAP_ALL"]
        container["HostConfig"]["CapAdd"]=["CAP_NET_BIND_SERVICE"]
        container["HostConfig"]["SecurityOpt"]=["no-new-privileges","apparmor=fixture-profile"]
        service["cap_drop"]=["all"]
        service["cap_add"]=["net_bind_service"]
        service["security_opt"]=["apparmor:fixture-profile","no-new-privileges=true"]
        guard.validate_compose(config,"songtag",container,image)
        service["security_opt"]=["apparmor:fixture-profile","no-new-privileges:false"]
        with self.assertRaises(guard.DeploymentError):
            guard.validate_compose(config,"songtag",container,image)

    def test_runtime_security_snapshot_replaces_stale_source_without_weakening(self):
        config, container, image=fixture()
        service=config["services"]["songtag"]
        container["HostConfig"]["CapDrop"]=["CAP_ALL"]
        container["HostConfig"]["CapAdd"]=["CAP_NET_BIND_SERVICE"]
        container["HostConfig"]["SecurityOpt"]=["no-new-privileges=true","label=disable"]
        service.update(cap_add=["SYS_ADMIN"],cap_drop=[],security_opt=["no-new-privileges:false"])
        # Initial source may differ; current Docker configuration is authoritative.
        guard.validate_compose(config,"songtag",container,image,check_security=False)
        security=guard.security_snapshot(container)
        self.assertEqual(security,{"cap_add":["NET_BIND_SERVICE"],"cap_drop":["ALL"],
                                  "security_opt":["no-new-privileges:true","label=disable"]})
        with tempfile.TemporaryDirectory() as tmp:
            path=pathlib.Path(tmp)/"override.yaml"
            guard.write_override(path,"songtag","spdsongtag:dev",{},security=security)
            content=path.read_text()
            self.assertIn('cap_add: !override ["NET_BIND_SERVICE"]',content)
            self.assertIn('cap_drop: !override ["ALL"]',content)
            self.assertIn('security_opt: !override ["no-new-privileges:true", "label=disable"]',content)
            self.assertNotIn("SYS_ADMIN",content)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
        resolved=copy.deepcopy(config)
        resolved["services"]["songtag"].update(security)
        guard.validate_compose(resolved,"songtag",container,image)
        resolved["services"]["songtag"]["cap_drop"]=[]
        with self.assertRaises(guard.DeploymentError):
            guard.validate_compose(resolved,"songtag",container,image)
        container["HostConfig"]["CapAdd"]=None
        container["HostConfig"]["CapDrop"]=None
        container["HostConfig"]["SecurityOpt"]=None
        with tempfile.TemporaryDirectory() as tmp:
            path=pathlib.Path(tmp)/"empty.yaml"
            guard.write_override(path,"songtag","spdsongtag:dev",{},security=guard.security_snapshot(container))
            for key in ("cap_add","cap_drop","security_opt"):
                self.assertIn(key+": !override []",path.read_text())

    def test_unreconstructable_security_profiles_fail_closed(self):
        _, container, _=fixture()
        for value in ('seccomp={"defaultAction":"SCMP_ACT_ERRNO"}',
                      "unknown-option=secret-value"):
            container["HostConfig"]["SecurityOpt"]=[value]
            with self.assertRaises(guard.DeploymentError) as error:
                guard.security_snapshot(container)
            self.assertNotIn("secret-value",str(error.exception))
            self.assertNotIn("defaultAction",str(error.exception))
        container["HostConfig"]["SecurityOpt"]=["seccomp=unconfined","no-new-privileges:true","no-new-privileges:false"]
        with self.assertRaises(guard.DeploymentError):
            guard.security_snapshot(container)

    def test_effective_process_semantics_image_defaults_and_custom_argv(self):
        config,container,old=fixture()
        service=config["services"]["songtag"]
        service["command"]="python -m spdsongtag"
        guard.validate_compose(config,"songtag",container,old)
        service["entrypoint"]=["/entry.sh"]
        self.assertIn("entrypoint",guard.compose_differences(config,"songtag",container,old))
        service.pop("command")
        self.assertIn("command",guard.compose_differences(config,"songtag",container,old))
        new=copy.deepcopy(old)
        new["Config"]["Cmd"]=["python","-m","spdsongtag","--new"]
        pinned,expected,rollback=guard.preserved_process(container,old,new)
        self.assertEqual(pinned,{"entrypoint":None,"command":None})
        self.assertEqual(expected["command"],new["Config"]["Cmd"])
        self.assertEqual(rollback["command"],old["Config"]["Cmd"])
        service.update(pinned)
        guard.validate_compose(config,"songtag",container,new,expected_process=expected)
        with tempfile.TemporaryDirectory() as tmp:
            path=pathlib.Path(tmp)/"default.yaml"
            guard.write_override(path,"songtag","spdsongtag:dev",{},process=pinned)
            self.assertIn("entrypoint: !reset null",path.read_text())
            self.assertIn("command: !reset null",path.read_text())
        container["Config"]["Entrypoint"]=["/bin/sh","-c"]
        container["Config"]["Cmd"]=["exec python -m spdsongtag --fixture=$TOKEN"]
        pinned,expected,rollback=guard.preserved_process(container,old,new)
        self.assertEqual(pinned,guard.actual_process(container))
        self.assertEqual(expected,rollback)
        service.update(pinned)
        guard.validate_compose(config,"songtag",container,new,expected_process=expected)
        with tempfile.TemporaryDirectory() as tmp:
            path=pathlib.Path(tmp)/"custom.yaml"
            guard.write_override(path,"songtag","spdsongtag:dev",{},process=pinned)
            self.assertIn('entrypoint: !override ["/bin/sh", "-c"]',path.read_text())
            self.assertIn("--fixture=$$TOKEN",path.read_text())
            self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
        # A non-null empty entrypoint suppresses the image CMD unless an
        # explicit command is also supplied.
        self.assertEqual(guard.effective_process({"entrypoint":[]},new),
                         {"entrypoint":[],"command":[]})

    def test_complete_preflight_names_only_and_no_relaxation(self):
        config,container,image=fixture()
        service=config["services"]["songtag"]
        service["environment"]["SPDTAG_ALLOWED_HOSTS"]="secret-value"
        service["cap_drop"]=[]
        service["security_opt"]=["no-new-privileges:false"]
        service["command"]=["secret-argv"]
        service["volumes"][1]["read_only"]=True
        service["ports"][0]["published"]="9999"
        service["user"]="0:0"
        service["privileged"]=True
        service["restart"]="always"
        fields=guard.compose_differences(config,"songtag",container,image)
        self.assertEqual(set(fields),{"environment","cap_drop","security_opt","command",
                                      "mounts","ports","user","privileged","restart"})
        with self.assertRaises(guard.DeploymentError) as error:
            guard.validate_compose(config,"songtag",container,image,check_environment=False,
                                   check_security=False,check_process=False)
        msg=str(error.exception)
        for field in ("mounts","ports","user","privileged","restart"):self.assertIn(field,msg)
        self.assertNotIn("secret-value",msg);self.assertNotIn("secret-argv",msg)
        self.assertNotIn("environment",msg);self.assertNotIn("security_opt",msg)

    def test_readonly_diagnose_reports_without_mutating(self):
        import contextlib,io
        config,container,image=fixture()
        container.update(Id="fixture-id",Image="fixture-image")
        container["Config"]["Labels"]={guard.LABEL_PREFIX+"project":"spdsongtag"}
        config["services"]["songtag"]["command"]=["secret-argv"]
        args=["docker","compose","--project-name","spdsongtag"]
        output=io.StringIO()
        with patch.object(guard,"inspect",return_value=container),patch.object(guard,"portainer_mappings",return_value=[]), \
             patch.object(guard,"discover",return_value=(args,"songtag",[])), \
             patch.object(guard,"image_inspect",return_value=image), \
             patch.object(guard,"command",return_value=json.dumps(config)) as command,contextlib.redirect_stdout(output):
            guard.diagnose()
        self.assertIn("command",output.getvalue());self.assertNotIn("secret-argv",output.getvalue())
        command.assert_called_once_with(*args,"config","--format","json")

    def test_compose_json_dollar_roundtrip_only_on_compose_output(self):
        serialized={"environment":{"ONE":"$$TOKEN","TWO":"$$$$literal","EMPTY":""},
                    "command":["$$TOKEN","$$$$literal"],"number":2}
        self.assertEqual(guard.decode_compose_config(serialized),
                         {"environment":{"ONE":"$TOKEN","TWO":"$$literal","EMPTY":""},
                          "command":["$TOKEN","$$literal"],"number":2})
        self.assertEqual(guard.env_dict(["TOKEN=$$literal"])["TOKEN"],"$$literal")

    def test_real_compose_private_override_resolves_actual_policy(self):
        if not shutil.which("docker"):
            self.skipTest("Docker Compose CLI not installed; executed on CI runner")
        if subprocess.run(["docker","compose","version"],capture_output=True).returncode:
            self.skipTest("Docker Compose plugin not installed")
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp);base=root/"compose.yaml";override=root/"private.yaml"
            (root/"stale.env").write_text("STALE_ENV=never\n")
            base.write_text(json.dumps({"services":{"songtag":{"image":"fixture:old","container_name":"spdsongtag",
                "entrypoint":["/stale"],"command":["stale"],"env_file":["stale.env"],"environment":{"STALE":"old"},
                "cap_add":["SYS_ADMIN"],"cap_drop":[],"security_opt":["no-new-privileges:false"],
                "volumes":[{"type":"volume","source":"data","target":"/data"}]}},
                "volumes":{"data":{}}}))
            security={"cap_add":["NET_BIND_SERVICE"],"cap_drop":["ALL"],"security_opt":["no-new-privileges:true"]}
            pins={"volumes":{"data":"old_data"},"networks":{"default":"old_default"}}
            environment={"SPDTAG_LITERAL":"a$TOKEN\nb","SPDTAG_DOUBLE":"$$literal","SPDTAG_EMPTY":""}
            def resolve(process):
                guard.write_override(override,"songtag","fixture:approved",environment,pins,security,process)
                result=subprocess.run(["docker","compose","--project-name","spdsongtag","-f",str(base),"-f",str(override),
                                       "config","--format","json"],text=True,capture_output=True,check=True)
                config=guard.decode_compose_config(json.loads(result.stdout));service=config["services"]["songtag"]
                self.assertEqual(service["environment"],environment)
                self.assertEqual(guard.normalized_caps(service.get("cap_add")),security["cap_add"])
                self.assertEqual(guard.normalized_caps(service.get("cap_drop")),security["cap_drop"])
                self.assertEqual(guard.normalized_security_options(service.get("security_opt")),security["security_opt"])
                self.assertEqual(config["volumes"]["data"]["name"],"old_data")
                self.assertEqual(config["networks"]["default"]["name"],"old_default")
                return service
            reset=resolve({"entrypoint":None,"command":None})
            self.assertIsNone(reset.get("entrypoint"));self.assertIsNone(reset.get("command"))
            custom={"entrypoint":["/bin/sh","-c"],"command":["exec fixture --arg=$TOKEN --double=$$literal"]}
            resolved=resolve(custom)
            self.assertEqual(resolved.get("entrypoint"),custom["entrypoint"])
            self.assertEqual(resolved.get("command"),custom["command"])

    def test_image_readability_probe_is_isolated_and_fail_closed(self):
        env={"PATH":"/usr/bin","PYTHONPATH":"/app/backend","SECRET_TOKEN":"never-copy"}
        paths=[]
        def prove(*args):
            self.assertEqual(args[:2],("docker","run"))
            self.assertIn("--rm",args);self.assertIn("--read-only",args)
            self.assertEqual(args[args.index("--network")+1],"none")
            self.assertEqual(args[args.index("--cap-drop")+1],"ALL")
            self.assertEqual(args[args.index("--user")+1],"1000:1000")
            self.assertEqual(args[args.index("--workdir")+1],"/app")
            self.assertNotIn("-v",args);self.assertNotIn("--mount",args)
            path=pathlib.Path(args[args.index("--env-file")+1]);paths.append(path)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
            text=path.read_text()
            self.assertIn("PYTHONPATH=/app/backend",text);self.assertNotIn("SECRET_TOKEN",text)
            self.assertIn("/app/backend/spdsongtag/__main__.py",args[-1])
            return ""
        with patch.object(guard,"command",side_effect=prove):
            guard.probe_image("fixture:approved","1000:1000",env,"/app")
        self.assertTrue(paths and not paths[0].exists())
        with patch.object(guard,"command",side_effect=guard.DeploymentError("private failure")):
            with self.assertRaisesRegex(guard.DeploymentError,"readability probe failed before stopping"):
                guard.probe_image("fixture:bad","1000:1000",env,"/app")

    def test_project_normalization_pins_physical_resources_and_rejects_unrelated(self):
        config, container, image = fixture()
        container["Id"]="legacy-id"
        pins=guard.resource_pins(config,"songtag")
        self.assertEqual(pins,{"volumes":{"data":"test_data"},"networks":{"default":"test_default"}})
        with tempfile.TemporaryDirectory() as tmp:
            path=pathlib.Path(tmp)/"override.yaml"
            guard.write_override(path,"songtag","spdsongtag:dev",{"EXACT":"preserved"},pins)
            content=path.read_text()
            self.assertIn('container_name: "spdsongtag"',content)
            self.assertIn('"data": !override\n    name: "test_data"\n    external: true',content)
            self.assertIn('"default": !override\n    name: "test_default"\n    external: true',content)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
        original=["docker","compose","--project-name","src","-f","old.yaml"]
        self.assertEqual(guard.project_args(original,"spdsongtag")[3],"spdsongtag")
        self.assertEqual(original[3],"src")
        with patch.object(guard,"project_members",side_effect=lambda name:{"legacy-id"} if name=="src" else set()):
            guard.assert_migration_safe(config,"songtag",container)
            config["services"]["other"]={}
            with self.assertRaises(guard.DeploymentError):guard.assert_migration_safe(config,"songtag",container)
        config["services"].pop("other")
        with patch.object(guard,"project_members",side_effect=lambda name:{"legacy-id","unrelated"} if name=="src" else set()):
            with self.assertRaises(guard.DeploymentError):guard.assert_migration_safe(config,"songtag",container)
        with patch.object(guard,"project_members",side_effect=lambda name:{"legacy-id"} if name=="src" else {"collision"}):
            with self.assertRaises(guard.DeploymentError):guard.assert_migration_safe(config,"songtag",container)

    def test_migration_success_and_rollback_preserve_dedicated_service(self):
        for failure in (None,"new-up","old-remove","pre-up"):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as tmp:
                root=pathlib.Path(tmp);repo=root/"repo";repo.mkdir()
                (repo/"frontend").mkdir();(repo/"backend/spdsongtag").mkdir(parents=True)
                (repo/"frontend/package.json").write_text('{"version":"0.7.8-beta.1"}')
                (repo/"backend/spdsongtag/__init__.py").write_text('__version__ = "0.7.8-beta.1"')
                original=repo/"compose.yaml";original.write_text("services: {}")
                owner=root/"home";owner.mkdir()
                config, old, image=fixture()
                old.update(Id="old-container",Image="old-image",State={"Running":True,"ExitCode":0})
                old["Config"]["Labels"]={guard.LABEL_PREFIX+"project":"src",
                    guard.LABEL_PREFIX+"service":"songtag",guard.LABEL_PREFIX+"project.working_dir":str(repo),
                    guard.LABEL_PREFIX+"project.config_files":str(original)}
                live=[copy.deepcopy(old)];history=[];sha="a"*40
                status={"configured":True,"active":0,"automation_paused":True,"identity":"fixture"}
                def fake_inspect(name):
                    self.assertIsNotNone(live[0])
                    return copy.deepcopy(live[0])
                def members(project):
                    if failure=="pre-up" and project=="spdsongtag" and live[0] is None:
                        return {"unrelated-concurrent-project"}
                    return {live[0]["Id"]} if live[0] and live[0]["Config"]["Labels"][guard.LABEL_PREFIX+"project"]==project else set()
                def backup(name,dest):
                    self.assertFalse(live[0]["State"]["Running"]);dest.write_bytes(b"fixture backup");history.append("backup")
                def fake_command(*args,**kwargs):
                    if args[0]=="git":
                        return sha+"\n" if "rev-parse" in args else ""
                    if args[:2]==("docker","tag"):return ""
                    if args[:2]==("docker","run"):
                        self.assertNotIn("stop",history)
                        self.assertIn("--read-only",args);self.assertIn("--network",args)
                        return ""
                    if args[:2]==("docker","exec"):return "1"
                    if args[:2]==("docker","stop"):
                        self.assertEqual(args[-1],live[0]["Id"]);live[0]["State"]["Running"]=False;history.append("stop");return ""
                    if args[:2]==("docker","rm"):
                        self.assertIn("backup",history);self.assertEqual(args[-1],live[0]["Id"])
                        self.assertNotIn("-v",args);self.assertFalse(live[0]["State"]["Running"])
                        if failure=="old-remove" and live[0]["Id"]=="old-container":
                            raise guard.DeploymentError("fixture remove failure")
                        history.append("rm:"+live[0]["Id"]);live[0]=None;return ""
                    if args[:2]==("docker","start"):
                        self.assertEqual(args[-1],"old-container");live[0]["State"]["Running"]=True;history.append("restart-original");return ""
                    if args[:2]==("docker","compose"):
                        project=args[args.index("--project-name")+1]
                        if "config" in args:
                            if project=="spdsongtag":
                                path=pathlib.Path(args[args.index("config")-1])
                                if path.name!="compose.yaml":
                                    self.assertIn('name: "test_data"',path.read_text());self.assertIn('name: "test_default"',path.read_text())
                            return json.dumps(config)
                        if "up" in args:
                            self.assertIsNone(live[0]);self.assertIn("--no-deps",args)
                            live[0]=copy.deepcopy(old);live[0]["Id"]="new-container" if project=="spdsongtag" else "rollback-container"
                            live[0]["Config"]["Labels"][guard.LABEL_PREFIX+"project"]=project
                            live[0]["Image"]="new-image" if project=="spdsongtag" else "old-image"
                            history.append("up:"+project)
                            if failure=="new-up" and project=="spdsongtag":raise guard.DeploymentError("fixture startup failure")
                            return ""
                    self.fail(repr(args))
                with patch.object(guard.Path,"home",return_value=owner), patch.object(guard,"command",side_effect=fake_command), \
                     patch.object(guard,"inspect",side_effect=fake_inspect),patch.object(guard,"image_inspect",return_value=image), \
                     patch.object(guard,"prepare_image",return_value=("spdsongtag:dev","new-image")),patch.object(guard,"portainer_mappings",return_value=[]), \
                     patch.object(guard,"project_members",side_effect=members),patch.object(guard,"state",return_value=status), \
                     patch.object(guard,"backup_data",side_effect=backup),patch.object(guard,"named_container",side_effect=lambda:copy.deepcopy(live[0])):
                    if failure:
                        with self.assertRaises(guard.DeploymentError):guard.deploy(sha,repo)
                        if failure=="new-up":
                            # New image could already have migrated SQLite: preserve
                            # the stopped target and forbid old-image startup.
                            self.assertEqual(live[0]["Config"]["Labels"][guard.LABEL_PREFIX+"project"],"spdsongtag")
                            self.assertEqual(live[0]["Image"],"new-image");self.assertFalse(live[0]["State"]["Running"])
                            self.assertNotIn("up:src",history);self.assertNotIn("restart-original",history)
                            self.assertNotIn("rm:new-container",history)
                            base=owner/".spdsongtag"/"deploy"/"spdsongtag"
                            self.assertEqual(len(list(base.glob("data-before-*.tar.gz"))),1)
                            plans=list(base.glob("rollback-*.yaml"))
                            self.assertEqual(len(plans),1)
                            self.assertIn("spdsongtag:rollback-",plans[0].read_text())
                            self.assertEqual(stat.S_IMODE(plans[0].stat().st_mode),0o600)
                        else:
                            self.assertEqual(live[0]["Config"]["Labels"][guard.LABEL_PREFIX+"project"],"src")
                            self.assertEqual(live[0]["Image"],"old-image");self.assertTrue(live[0]["State"]["Running"])
                            if failure=="old-remove":
                                self.assertIn("restart-original",history);self.assertNotIn("rm:old-container",history)
                            else:
                                self.assertIn("rm:old-container",history);self.assertIn("up:src",history)
                                self.assertNotIn("up:spdsongtag",history)
                    else:
                        guard.deploy(sha,repo)
                        self.assertEqual(live[0]["Config"]["Labels"][guard.LABEL_PREFIX+"project"],"spdsongtag")
                        self.assertEqual(live[0]["Image"],"new-image")
                        self.assertEqual(history,["stop","backup","rm:old-container","up:spdsongtag"])
                    self.assertEqual(guard.mounts_actual(live[0]),guard.mounts_actual(old))
                    self.assertEqual(guard.env_dict(live[0]["Config"]["Env"]),guard.env_dict(old["Config"]["Env"]))

    def test_portainer_path_resolution_and_ambiguous_mappings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp)
            for name in ("portainer-1","portainer-2"):
                base=root/name/"compose"/"42"; base.mkdir(parents=True)
                (base/"docker-compose.yml").write_text("services: {}\n")
            raw="/data/compose/42/docker-compose.yml"
            first=(pathlib.Path("/data"),root/"portainer-1")
            second=(pathlib.Path("/data"),root/"portainer-2")
            self.assertEqual(guard.path_on_host(raw,[first]),root/"portainer-1/compose/42/docker-compose.yml")
            with self.assertRaises(guard.DeploymentError):guard.path_on_host(raw,[first,second])
            with self.assertRaises(guard.DeploymentError):guard.path_on_host("/data/../elsewhere",[first])

    def test_busy_or_unpaused_blocks(self):
        baseline={"configured":True,"active":0,"automation_paused":True}
        guard.assert_idle(baseline)
        for change in ({"configured":False},{"active":1},{"automation_paused":False}):
            with self.assertRaises(guard.DeploymentError):guard.assert_idle(baseline|change)


class PausedQueueProbeTests(unittest.TestCase):
    def test_only_dormant_automatic_jobs_are_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = pathlib.Path(tmp) / "spdsongtag.sqlite3"
            c = sqlite3.connect(db)
            c.executescript("CREATE TABLE settings(key TEXT, value TEXT); CREATE TABLE jobs(state TEXT, params TEXT);")
            c.execute("INSERT INTO settings VALUES ('password_hash','fixture-only')")
            c.execute("INSERT INTO settings VALUES ('automation',?)", (json.dumps({"paused":True}),))
            def probe():
                c.commit()
                return json.loads(subprocess.check_output([sys.executable,"-c",guard.STATE_PROBE],env={**os.environ,"SPDTAG_DATA_DIR":tmp},text=True))
            for state in ("queued", "waiting_provider", "deferred"):
                c.execute("INSERT INTO jobs VALUES (?,?)", (state,json.dumps({"automation_run":3})))
            status=probe()
            self.assertEqual(status["frozen_automation"],3)
            self.assertEqual(status["active"],0)
            guard.assert_idle(status)
            for state,params in (("running", {"automation_run":3}),("queued", {}),("waiting_provider", {})):
                c.execute("INSERT INTO jobs VALUES (?,?)", (state,json.dumps(params)))
                self.assertEqual(probe()["active"],1)
                with self.assertRaises(guard.DeploymentError):guard.assert_idle(probe())
                c.execute("DELETE FROM jobs WHERE rowid=(SELECT MAX(rowid) FROM jobs)")
            c.execute("CREATE TABLE tag_undo_temps(operation_id TEXT)")
            c.execute("INSERT INTO tag_undo_temps VALUES ('fixture-op')")
            self.assertEqual(probe()["active"],1)
            with self.assertRaises(guard.DeploymentError):guard.assert_idle(probe())
            c.execute("DELETE FROM tag_undo_temps")
            guard.assert_idle(probe())
            c.execute("INSERT INTO settings VALUES ('organizer_automation',?)", (json.dumps({"paused":True}),))
            c.execute("INSERT INTO jobs VALUES ('queued',?)", (json.dumps({"naming":{}}),))
            self.assertEqual(probe()["frozen_automation"],4)
            guard.assert_idle(probe())
            c.execute("UPDATE settings SET value=? WHERE key='organizer_automation'", (json.dumps({"paused":False}),))
            with self.assertRaises(guard.DeploymentError):guard.assert_idle(probe())
            c.execute("DELETE FROM jobs WHERE params LIKE '%naming%'")
            c.execute("DELETE FROM settings WHERE key='organizer_automation'")
            c.execute("UPDATE settings SET value=? WHERE key='automation'", (json.dumps({"paused":False}),))
            self.assertEqual(probe()["active"],3)
            with self.assertRaises(guard.DeploymentError):guard.assert_idle(probe())
            c.close()
