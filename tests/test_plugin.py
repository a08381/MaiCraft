import asyncio
import importlib.util
import json
import logging
import os
import sys
import tomllib
from pathlib import Path

import pytest
from maibot_sdk import PluginContext
from maibot_sdk.context import PluginPaths


ROOT = Path(__file__).resolve().parents[1]


def load_entrypoint():
    spec = importlib.util.spec_from_file_location(
        "maicraft_entry",
        ROOT / "plugin.py",
        submodule_search_locations=[str(ROOT)],
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_manifest_is_v2_adapter():
    manifest = json.loads((ROOT / "_manifest.json").read_text(encoding="utf-8"))
    assert manifest["manifest_version"] == 2
    assert manifest["plugin_type"] == "adapter"
    assert manifest["host_application"] == {"min_version": "1.4.9", "max_version": "1.4.9"}
    assert manifest["sdk"] == {"min_version": "2.23.0", "max_version": "2.23.0"}


def test_entrypoint_creates_plugin():
    module = load_entrypoint()
    plugin = module.create_plugin()
    assert plugin.config_model is not None
    plugin.set_plugin_config(plugin.get_default_config())
    assert plugin.config.connection.enabled is False
    assert tomllib.loads((ROOT / "config.example.toml").read_text(encoding="utf-8")) == plugin.get_default_config()


def test_invalid_config_is_rejected():
    load_entrypoint()
    config_module = sys.modules["maicraft_entry.plugin.config"]

    with pytest.raises(ValueError):
        config_module.MinecraftConfig(connection={"port": 0})
    with pytest.raises(ValueError):
        config_module.MinecraftConfig(automation={"max_duration_ms": 0})


def test_disabled_lifecycle_does_not_probe_node(tmp_path, monkeypatch):
    async def scenario():
        plugin = load_entrypoint().create_plugin()
        states = []

        async def rpc(method, plugin_id, payload):
            assert plugin_id == "maicraft.minecraft-adapter"
            assert method == "host.update_message_gateway_state"
            states.append(payload["ready"])
            return {"accepted": True}

        plugin._set_context(PluginContext(
            "maicraft.minecraft-adapter", rpc_call=rpc,
            paths=PluginPaths(data_dir=tmp_path / "data", runtime_dir=tmp_path / "runtime"),
        ))
        plugin.set_plugin_config(plugin.get_default_config())

        def unexpected_lookup(*args, **kwargs):
            raise AssertionError("disabled connection must not look up Node.js or npm")

        monkeypatch.setattr(sys.modules["maicraft_entry.plugin.worker_build"].shutil, "which", unexpected_lookup)
        await plugin.on_load()
        assert plugin._worker is None
        await plugin.on_unload()
        assert not any(states)
        assert not (tmp_path / "data" / "MaiCraft").exists()

    asyncio.run(scenario())


def test_authenticated_profile_identity_controls_gateway_and_mentions(tmp_path):
    async def scenario():
        plugin = load_entrypoint().create_plugin()
        plugin.set_plugin_config(plugin.get_default_config())
        plugin._active = plugin.config.model_copy(deep=True)
        plugin._active.connection.username = "AuthCache"
        plugin._active.connection.auth = "microsoft"
        states = []
        incoming = []
        contexts = []

        async def rpc(method, plugin_id, payload):
            assert plugin_id == "maicraft.minecraft-adapter"
            if method == "host.update_message_gateway_state":
                states.append(payload)
                return {"accepted": True}
            if method == "host.route_message":
                incoming.append(payload)
                return {"accepted": True}
            assert method == "cap.call" and payload["capability"] == "llm.generate"
            contexts.append(json.loads(payload["args"]["prompt"][1]["content"]))
            return {"success": True, "response": '{"mode":"ignore","reason":"identity_probe"}'}

        plugin._set_context(PluginContext(
            "maicraft.minecraft-adapter", rpc_call=rpc,
            paths=PluginPaths(data_dir=tmp_path / "data", runtime_dir=tmp_path / "runtime"),
        ))
        plugin_module = sys.modules["maicraft_entry.plugin"]
        worker = plugin_module.WorkerSupervisor(
            ROOT, tmp_path / "runtime", plugin._active.connection, plugin._active.worker,
            logging.getLogger("maicraft.identity-test"), plugin._on_worker_event, plugin._update_gateway_state,
        )
        worker.session_id = "profile-session"
        worker.events.reset(worker.session_id)
        plugin._worker = worker
        plugin._executor = plugin_module.ToolExecutor(worker, plugin._active, plugin.ctx.logger)
        plugin._scheduler = plugin_module.TaskScheduler(plugin._executor, tmp_path / "data", plugin.ctx.logger)

        async def dispatch(event, payload, sequence):
            frame = {"version": 1, "kind": "event", "event": event, "sequence": sequence, "timestamp": 1000, "payload": payload}
            worker._validator.validate(frame)
            await worker._dispatch(frame)

        await dispatch("ready", {"capabilities": ["chat_action", "observe"], "minecraft_version": "26.3", "experimental": True}, 1)
        await dispatch("authentication", {"state": "authenticated"}, 2)
        assert not plugin._gateway_ready and states == []
        await dispatch("spawn", {"username": "RealProfile", "dimension": "overworld"}, 3)
        assert worker.online and plugin._gateway_ready
        assert states[-1]["account_id"] == "RealProfile"
        assert plugin._active.connection.username == "AuthCache"
        await dispatch("chat", {"username": "RealProfile", "message": "self echo", "dimension": "overworld"}, 4)
        assert incoming == []
        await dispatch("chat", {"username": "AuthCache", "message": "another player's message", "dimension": "overworld"}, 5)
        assert incoming[-1]["message"]["account_id"] == "RealProfile"
        assert incoming[-1]["route_metadata"]["self_id"] == "RealProfile"

        plugin._active.models.enabled = True
        conversation = asyncio.create_task(plugin._run_conversation())
        try:
            await dispatch("chat", {"username": "Tester", "message": "@RealProfile 看看周围", "dimension": "overworld"}, 6)
            await asyncio.wait_for(plugin._messages.join(), 5)
            assert contexts[-1]["message"]["mentioned"] is True
        finally:
            conversation.cancel()
            await asyncio.gather(conversation, return_exceptions=True)
        await plugin.on_unload()
        assert not states[-1]["ready"] and states[-1]["account_id"] == "RealProfile"
        assert plugin._worker is None

    asyncio.run(scenario())


@pytest.mark.parametrize("version", ["1.21.1", "26.3"])
def test_real_worker_gateway_and_recovery(tmp_path, version, prepared_worker):
    runtime_root, data_dir = prepared_worker

    async def scenario():
        server = await asyncio.create_subprocess_exec(
            "node", str(runtime_root / "worker" / "dist" / "scripts" / "test-server.js"),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            env={**os.environ, "MAICRAFT_TEST_VERSION": version},
        )
        assert server.stdout is not None and server.stdin is not None
        plugin = load_entrypoint().create_plugin()
        states = asyncio.Queue()
        incoming = asyncio.Queue()

        async def rpc(method, plugin_id, payload):
            assert plugin_id == "maicraft.minecraft-adapter"
            if method == "host.update_message_gateway_state":
                await states.put(payload["ready"])
            if method == "host.route_message":
                await incoming.put(payload)
            return {"accepted": True}

        plugin._set_context(PluginContext(
            "maicraft.minecraft-adapter", rpc_call=rpc,
            paths=PluginPaths(data_dir=data_dir, runtime_dir=tmp_path / "runtime"),
        ))
        try:
            address = json.loads(await asyncio.wait_for(server.stdout.readline(), 10))
            config = plugin.get_default_config()
            config["connection"].update({
                "enabled": True, "port": address["port"], "version": version,
                "experimental": version == "26.3", "chat_cooldown_ms": 1000,
                "profiles_folder": "custom-profiles",
            })
            config["worker"].update({"restart_delay_ms": 50, "stop_timeout_ms": 1000})
            plugin.set_plugin_config(config)
            await plugin.on_load()
            worker = plugin._worker
            assert worker is not None and worker.online and plugin._gateway_ready
            assert worker._connection.profiles_folder == str((data_dir / "custom-profiles").resolve())
            assert await asyncio.wait_for(states.get(), 5) is False
            assert await asyncio.wait_for(states.get(), 5) is True
            inbound = await asyncio.wait_for(incoming.get(), 5)
            assert inbound["message"]["raw_message"] == [{"type": "text", "data": "你好，MaiCraft"}]
            assert inbound["message"]["message_info"]["group_info"]["group_id"] == "minecraft:public"
            assert inbound["external_message_id"].startswith(worker.session_id + ":")
            assert inbound["route_metadata"]["server"].endswith(str(address["port"]))
            health = await worker.request("health", {})
            assert health["version"] == version
            assert health["protocol_version"] == (777 if version == "26.3" else 767)
            assert health["authenticated"] is True
            snapshot = await worker.request("observe", {})
            assert snapshot["snapshot_version"] == 1
            assert snapshot["connection"] == {"state": "online", "authenticated": True}
            assert snapshot["server"]["version"] == version
            assert snapshot["health"] == snapshot["hunger"] == 20
            assert snapshot["position"] == {"x": 8, "y": 64, "z": 8}
            assert snapshot["task"] is snapshot["danger"] is None
            assert worker.state.snapshot == snapshot
            assert worker.state.session_id == worker.session_id
            assert worker.state.online
            old_state = worker.state
            while not worker.events.queue.empty():
                worker.events.queue.get_nowait()
            server.stdin.write(b"move\nhurt\nentity-spawn\ninventory\nblock\n")
            await server.stdin.drain()
            changed = set()
            async with asyncio.timeout(10):
                while True:
                    event = await worker.events.queue.get()
                    if event.event != "snapshot":
                        continue
                    changed.update(event.payload["changed"])
                    current = event.payload["snapshot"]
                    if (
                        current["position"]["x"] == 9 and current["health"] == 12
                        and current["hunger"] == 15 and any(entity["id"] == 100 for entity in current["entities"])
                        and any(item["name"] == "stone" and item["count"] == 4 for item in current["inventory"]["items"])
                        and any(block["name"] == "gold_block" for block in current["blocks"])
                    ):
                        break
            assert {"position", "health", "hunger", "entities", "inventory", "blocks"} <= changed
            assert worker.state.snapshot == current
            outbound = {
                "platform": "minecraft", "message_info": {"group_info": {"group_id": "minecraft:public"}},
                "raw_message": [{"type": "text", "data": "来自 MaiBot https://example.com"}],
            }
            assert (await plugin.send_to_platform(outbound))["success"] is True
            submitted = json.loads(await asyncio.wait_for(server.stdout.readline(), 5))
            assert submitted == {"event": "chat", "message": "来自 MaiBot https://example.com"}
            outbound["raw_message"][0]["data"] = "/op Tester"
            assert (await plugin.send_to_platform(outbound))["success"] is False
            outbound["message_info"]["group_info"]["group_id"] = "other-server"
            assert (await plugin.send_to_platform(outbound))["success"] is False

            request = asyncio.create_task(worker.request("chat_action", {"text": "cancel me"}))
            await asyncio.sleep(0.05)
            request.cancel()
            with pytest.raises(asyncio.CancelledError):
                await request
            assert not worker._pending
            worker._config.request_timeout_ms = 100
            with pytest.raises(RuntimeError, match="请求超时|deadline_exceeded"):
                await worker.request("chat_action", {"text": "timeout, do not submit"})
            worker._config.request_timeout_ms = 5000
            assert not worker._pending

            old_process = worker._process
            old_session = worker.session_id
            assert old_process is not None
            request = asyncio.create_task(worker.request("chat_action", {"text": "do not replay"}))
            await asyncio.sleep(0.05)
            old_process.kill()
            with pytest.raises(RuntimeError):
                await request
            assert await asyncio.wait_for(states.get(), 5) is False
            assert not old_state.online and old_state.snapshot is None
            assert await asyncio.wait_for(states.get(), 10) is True
            assert old_process.returncode is not None
            assert worker.session_id != old_session
            assert worker._process is not None and worker._process.pid != old_process.pid
            assert worker.state.session_id == worker.session_id
            assert worker.state is not old_state and worker.state.online
            assert (await worker.request("observe", {}))["snapshot_version"] == 1

            server.stdin.write(b"death\n")
            await server.stdin.drain()
            assert await asyncio.wait_for(states.get(), 5) is False
            server.stdin.write(b"respawn\n")
            await server.stdin.drain()
            assert await asyncio.wait_for(states.get(), 5) is True

            current_process = worker._process
            config["connection"]["enabled"] = False
            plugin.set_plugin_config(config)
            await plugin.on_config_update("self", config, "test")
            assert current_process is not None and current_process.returncode is not None
            assert plugin._worker is None and worker._task is None
            assert not worker.state.online and worker.state.snapshot is None
            assert not plugin._gateway_ready
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(server.stdout.readline(), 0.2)
        finally:
            await plugin.on_unload()
            server.terminate()
            await asyncio.wait_for(server.wait(), 5)

    asyncio.run(scenario())


def test_real_server_authentication_gates_gateway(tmp_path, monkeypatch, prepared_worker):
    runtime_root, data_dir = prepared_worker
    password = '{{SECRET_ztecc3rd}}'
    monkeypatch.setenv("MAICRAFT_TEST_LOGIN_PASSWORD", password)

    async def scenario():
        server = await asyncio.create_subprocess_exec(
            "node", str(runtime_root / "worker" / "dist" / "scripts" / "test-server.js"),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            env={**os.environ, "MAICRAFT_TEST_PASSWORD": password},
        )
        assert server.stdout is not None and server.stdin is not None
        plugin = load_entrypoint().create_plugin()
        states = []
        incoming = asyncio.Queue()

        async def rpc(method, plugin_id, payload):
            assert plugin_id == "maicraft.minecraft-adapter"
            if method == "host.update_message_gateway_state":
                states.append(payload["ready"])
            if method == "host.route_message":
                await incoming.put(payload)
            return {"accepted": True}

        plugin._set_context(PluginContext(
            "maicraft.minecraft-adapter", rpc_call=rpc,
            paths=PluginPaths(data_dir=data_dir, runtime_dir=tmp_path / "runtime"),
        ))
        address = json.loads(await asyncio.wait_for(server.stdout.readline(), 10))
        config = plugin.get_default_config()
        config["connection"].update({
            "enabled": True, "port": address["port"], "version": "1.21.1",
            "login_password_env": "MAICRAFT_TEST_LOGIN_PASSWORD", "login_timeout_ms": 10000,
        })
        config["worker"]["max_restarts"] = 0
        plugin.set_plugin_config(config)
        loading = asyncio.create_task(plugin.on_load())
        try:
            async with asyncio.timeout(10):
                while plugin._worker is None or not plugin._worker._spawned:
                    await asyncio.sleep(0.01)
            worker = plugin._worker
            assert worker is not None and not worker.online
            assert not plugin._gateway_ready and not loading.done()
            assert states == [False]
            assert incoming.empty()
            health = await worker.request("health", {})
            assert health["connected"] is False and health["authenticated"] is False
            server.stdin.write(b"player-login-prompt\n")
            await server.stdin.drain()
            await asyncio.sleep(0.1)
            server.stdin.write(b"status\n")
            await server.stdin.drain()
            assert json.loads(await asyncio.wait_for(server.stdout.readline(), 5))["login_attempts"] == 0
            server.stdin.write(b"login-prompt\nlogin-prompt\n")
            await server.stdin.drain()
            submitted = json.loads(await asyncio.wait_for(server.stdout.readline(), 5))
            assert submitted == {"event": "login", "attempts": 1, "password_matches": True}
            assert not worker.online and not plugin._gateway_ready
            server.stdin.write(b"login-success\n")
            await server.stdin.drain()
            await asyncio.wait_for(loading, 5)
            assert worker.online and plugin._gateway_ready
            assert states == [False, True]
            server.stdin.write(b"chat\n")
            await server.stdin.drain()
            assert (await asyncio.wait_for(incoming.get(), 5))["message"]["raw_message"] == [
                {"type": "text", "data": "你好，MaiCraft"}
            ]
            server.stdin.write(b"status\n")
            await server.stdin.drain()
            status = json.loads(await asyncio.wait_for(server.stdout.readline(), 5))
            assert status["login_attempts"] == 1
        finally:
            if not loading.done():
                loading.cancel()
                await asyncio.gather(loading, return_exceptions=True)
            await plugin.on_unload()
            server.terminate()
            await asyncio.wait_for(server.wait(), 5)

    asyncio.run(scenario())
