from __future__ import annotations

import json
from datetime import datetime, timezone

from maibot_sdk import Command, MaiBotPlugin


class AcceptanceProbe(MaiBotPlugin):
    async def on_load(self) -> None:
        self.ctx.paths.data_dir.mkdir(parents=True, exist_ok=True)
        self.ctx.logger.info("MAICRAFT_ACCEPTANCE probe loaded")

    async def on_unload(self) -> None:
        self.ctx.logger.info("MAICRAFT_ACCEPTANCE probe unloaded")

    async def on_config_update(self, scope: str, config_data: dict[str, object], version: str) -> None:
        del scope, config_data, version

    @Command(
        "acceptance_echo", pattern=r"^MAICRAFT_ACCEPT (?P<token>[A-Za-z0-9_-]+)$",
        intercept_message_level=1,
    )
    async def echo(
        self, stream_id: str, platform: str, group_id: str, user_id: str,
        matched_groups: dict[str, str], **kwargs: object,
    ) -> tuple[bool, None, bool]:
        del kwargs
        if platform != "minecraft" or group_id != "acceptance-local":
            return False, None, True
        token = matched_groups["token"]
        sent = await self.ctx.send.text(f"MAICRAFT_ACK {token}", stream_id)
        with (self.ctx.paths.data_dir / "roundtrips.jsonl").open("a", encoding="utf-8") as evidence:
            evidence.write(json.dumps({
                "at": datetime.now(timezone.utc).isoformat(), "token": token,
                "stream_id": stream_id, "platform": platform, "group_id": group_id,
                "user_id": user_id, "sent": sent,
            }, ensure_ascii=False) + "\n")
        if not sent:
            raise RuntimeError("Host send.text did not deliver the acceptance reply")
        return True, None, True


def create_plugin() -> AcceptanceProbe:
    return AcceptanceProbe()
