"""测试用的假 ACP 对方：回答分三段发回，中间用一次工具；问题里有“permission”就先要权限；有“slow”就慢慢发（好测停止）。"""
import asyncio
from uuid import uuid4
from acp import PROTOCOL_VERSION, Agent, InitializeResponse, NewSessionResponse, PromptResponse, run_agent
from acp.schema import (AgentMessageChunk, TextContentBlock, ToolCallStart, ToolCallProgress, PermissionOption,
                        ToolCallUpdate, AgentCapabilities, PromptCapabilities)


class Fake(Agent):
    def on_connect(self, conn):
        self.conn = conn; self.cancelled = False

    async def initialize(self, protocol_version, client_capabilities=None, client_info=None, **kw):
        return InitializeResponse(protocol_version=PROTOCOL_VERSION,
                                  agent_capabilities=AgentCapabilities(prompt_capabilities=PromptCapabilities(image=True)))

    async def new_session(self, cwd, mcp_servers=None, **kw):
        return NewSessionResponse(session_id=uuid4().hex)

    async def cancel(self, session_id, **kw):
        self.cancelled = True

    async def prompt(self, session_id, prompt, **kw):
        self.cancelled = False
        text = " ".join(getattr(b, "text", "") or "" for b in prompt)
        imgs = sum(1 for b in prompt if getattr(b, "type", "") == "image")
        say = lambda s: self.conn.session_update(session_id=session_id, update=AgentMessageChunk(content=TextContentBlock(type="text", text=s)))
        await self.conn.session_update(session_id=session_id, update=ToolCallStart(tool_call_id="t1", title="List files", status="in_progress"))
        await self.conn.session_update(session_id=session_id, update=ToolCallProgress(tool_call_id="t1", status="completed"))
        if "permission" in text:
            r = await self.conn.request_permission(session_id=session_id, tool_call=ToolCallUpdate(tool_call_id="t2", title="Delete x.txt"),
                                                   options=[PermissionOption(option_id="ok", name="Allow", kind="allow_once"),
                                                            PermissionOption(option_id="no", name="Reject", kind="reject_once")])
            o = r.outcome
            await say("perm=" + (getattr(o, "option_id", "") if getattr(o, "outcome", "") == "selected" else "denied") + " ")
        parts = ["Hello", " from", f" fake (img={imgs})"]
        for i, part in enumerate(parts * (20 if "slow" in text else 1)):
            if self.cancelled:
                return PromptResponse(stop_reason="cancelled")
            await say(part)
            if "slow" in text:
                await asyncio.sleep(0.1)
        if "usage" in text:                      # 报这段对话用了多少（DeepSeek Harness 会报）
            from acp.schema import UsageUpdate
            await self.conn.session_update(session_id=session_id, update=UsageUpdate(used=49152, size=131072))
        return PromptResponse(stop_reason="end_turn")


if __name__ == "__main__":
    asyncio.run(run_agent(Fake()))
