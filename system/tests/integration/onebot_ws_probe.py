#!/usr/bin/env python3
# Inari · 模拟 SnowLuma 的最小反向 WebSocket 集成探测
# 文件：system/tests/integration/onebot_ws_probe.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncio, json, os, time, websockets.asyncio.client
# 联动：无直接导入方
# 层级：Test — 单元/集成测试
"""模拟 SnowLuma 的最小 OneBot v11 反向 WebSocket 集成探测。

运行环境需要已启动 AstrBot（默认 ws://127.0.0.1:6199/ws），并注入
ONEBOT_ACCESS_TOKEN。AstrBot 适配器可能先查询群成员/消息详情，本脚本会
自动应答这些查询，只对发送消息动作做断言。不会打印 Token。
"""

from __future__ import annotations

import asyncio
import json
import os
import time

from websockets.asyncio.client import connect

URL = os.environ.get("ONEBOT_WS_URL", "ws://127.0.0.1:6199/ws")
ACTION_TIMEOUT = float(os.environ.get("ONEBOT_WS_PROBE_TIMEOUT", "22"))
TOKEN = os.environ["ONEBOT_ACCESS_TOKEN"]
# 仅在显式设置时做精确断言；真实 LLM 模式下只要求有非空文本回复。
EXPECTED_REPLY = os.environ.get("ONEBOT_WS_PROBE_EXPECT_REPLY") or None
SELF_ID = int(os.environ.get("ONEBOT_WS_PROBE_SELF_ID", "10001"))
GROUP_ID = int(os.environ.get("ONEBOT_WS_PROBE_GROUP_ID", "20001"))
USER_ID = int(os.environ.get("ONEBOT_WS_PROBE_USER_ID", "123456"))
SEND_ACTIONS = {"send_msg", "send_private_msg", "send_group_msg"}


# ============================================================================
# 1. 主要实现
# ============================================================================
def _text_of(params: dict) -> str:
    """_text_of：模拟 SnowLuma 的最小反向 WebSocket 集成探测的内部辅助操作。

    Args:
        params: 参数。（dict）

    Returns:
        str。
    """
    message = params.get("message")
    if isinstance(message, str):
        return message
    if isinstance(message, list):
        return "".join(
            str(segment.get("data", {}).get("text", ""))
            for segment in message
            if isinstance(segment, dict) and segment.get("type") == "text"
        )
    return ""


async def _reply_to_action(ws, request: dict) -> tuple[str, dict]:
    """_reply_to_action：模拟 SnowLuma 的最小反向 WebSocket 集成探测的内部辅助操作。

    Args:
        ws: 参数。
        request: 标准化请求对象。（dict）

    Returns:
        tuple[str, dict]。
    """
    action = request.get("action", "")
    params = request.get("params", {})
    if action == "get_msg":
        data = {
            "time": int(time.time()),
            "message_type": "group",
            "message_id": 999,
            "real_id": 999,
            "sender": {"user_id": SELF_ID, "nickname": "Inari"},
            "message": [{"type": "text", "data": {"text": "bot earlier message"}}],
        }
    elif action in {"get_group_member_info", "get_stranger_info"}:
        data = {
            "user_id": params.get("user_id", USER_ID),
            "nickname": "tester",
            "card": "tester",
            "sex": "unknown",
            "age": 0,
            "area": "",
            "level": 1,
            "role": "member",
            "title": "",
        }
    elif action.startswith("send_"):
        data = {"message_id": 7777}
    else:
        data = {}
    await ws.send(
        json.dumps(
            {
                "status": "ok",
                "retcode": 0,
                "data": data,
                "echo": request.get("echo"),
            }
        )
    )
    return action, params


async def _expect_action(ws, timeout: float | None = None) -> tuple[str, dict]:
    """_expect_action：模拟 SnowLuma 的最小反向 WebSocket 集成探测的内部辅助操作。

    Args:
        ws: 参数。
        timeout: 参数。（float | None）

    Returns:
        tuple[str, dict]。
    """
    timeout = ACTION_TIMEOUT if timeout is None else timeout
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("no OneBot action received")
        raw = await asyncio.wait_for(ws.recv(), remaining)
        message = json.loads(raw)
        if "action" in message:
            action, params = await _reply_to_action(ws, message)
            if action in SEND_ACTIONS:
                return action, params


def _private_event(message_id: int, text: str) -> dict:
    """_private_event：模拟 SnowLuma 的最小反向 WebSocket 集成探测的内部辅助操作。

    Args:
        message_id: 参数。（int）
        text: 文本内容。（str）

    Returns:
        dict。
    """
    return {
        "time": int(time.time()),
        "self_id": SELF_ID,
        "post_type": "message",
        "message_type": "private",
        "sub_type": "friend",
        "message_id": message_id,
        "user_id": USER_ID,
        "message": [{"type": "text", "data": {"text": text}}],
        "raw_message": text,
        "font": 0,
        "sender": {"user_id": USER_ID, "nickname": "tester"},
    }


def _group_event(message_id: int, segments: list, raw: str) -> dict:
    """_group_event：模拟 SnowLuma 的最小反向 WebSocket 集成探测的内部辅助操作。

    Args:
        message_id: 参数。（int）
        segments: 参数。（list）
        raw: 参数。（str）

    Returns:
        dict。
    """
    return {
        "time": int(time.time()),
        "self_id": SELF_ID,
        "post_type": "message",
        "message_type": "group",
        "sub_type": "normal",
        "message_id": message_id,
        "group_id": GROUP_ID,
        "user_id": USER_ID,
        "message": segments,
        "raw_message": raw,
        "font": 0,
        "sender": {"user_id": USER_ID, "nickname": "tester"},
    }


def _assert_chat_reply(text: str) -> None:
    """_assert_chat_reply：模拟 SnowLuma 的最小反向 WebSocket 集成探测的内部辅助操作。

    Args:
        text: 文本内容。（str）

    Returns:
        None。
    """
    assert text, "expected a non-empty chat reply"
    if EXPECTED_REPLY is not None:
        assert text == EXPECTED_REPLY, text


def _assert_send(action: str, params: dict, message_type: str) -> None:
    """_assert_send：模拟 SnowLuma 的最小反向 WebSocket 集成探测的内部辅助操作。

    Args:
        action: 参数。（str）
        params: 参数。（dict）
        message_type: 参数。（str）

    Returns:
        None。
    """
    assert action in SEND_ACTIONS, action
    if action == "send_msg":
        assert params.get("message_type") == message_type, params
    elif message_type == "private":
        assert action == "send_private_msg", action
    else:
        assert action == "send_group_msg", action


async def main() -> None:
    """main：实现模拟 SnowLuma 的最小反向 WebSocket 集成探测对应逻辑。

    Returns:
        None。
    """
    headers = {
        "X-Self-ID": str(SELF_ID),
        "X-Client-Role": "Universal",
        "Authorization": f"Bearer {TOKEN}",
    }
    async with connect(URL, additional_headers=headers, open_timeout=5) as ws:
        await ws.send(json.dumps(_private_event(1, "你好")))
        action, params = await _expect_action(ws)
        _assert_send(action, params, "private")
        _assert_chat_reply(_text_of(params))
        print("private chat: OK")

        await ws.send(json.dumps(_private_event(2, "/ping")))
        action, params = await _expect_action(ws)
        _assert_send(action, params, "private")
        assert _text_of(params) == "pong", _text_of(params)
        print("private /ping: OK")

        await ws.send(
            json.dumps(
                _group_event(
                    3,
                    [{"type": "text", "data": {"text": "普通群聊"}}],
                    "普通群聊",
                )
            )
        )
        try:
            await _expect_action(ws, timeout=1.2)
        except TimeoutError:
            print("group non-mention ignored: OK")
        else:
            raise AssertionError("group non-mention should not trigger")

        await ws.send(
            json.dumps(
                _group_event(
                    4,
                    [
                        {"type": "at", "data": {"qq": str(SELF_ID)}},
                        {"type": "text", "data": {"text": " 群聊测试"}},
                    ],
                    f"[CQ:at,qq={SELF_ID}] 群聊测试",
                )
            )
        )
        action, params = await _expect_action(ws)
        _assert_send(action, params, "group")
        assert params.get("group_id") == GROUP_ID, params
        _assert_chat_reply(_text_of(params))
        print("group @ mention: OK")

        await ws.send(
            json.dumps(
                _group_event(
                    5,
                    [
                        {"type": "reply", "data": {"id": "999"}},
                        {"type": "text", "data": {"text": "引用测试"}},
                    ],
                    "[CQ:reply,id=999] 引用测试",
                )
            )
        )
        action, params = await _expect_action(ws)
        if action == "get_msg":
            action, params = await _expect_action(ws)
        _assert_send(action, params, "group")
        _assert_chat_reply(_text_of(params))
        print("group reply-to-bot: OK")


if __name__ == "__main__":
    asyncio.run(main())
