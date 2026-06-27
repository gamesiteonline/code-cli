"""LLM provider abstraction.

Each provider exposes a uniform interface so `app.py` and `agent.py` don't have
to care whether they're talking to Claude, GPT-5, or a local Ollama model.

Two surfaces:

- `stream_chat(...)` — yields plain text deltas. Used for simple Q&A turns.
- `stream_with_tools(...)` — yields either text deltas or ToolCall events, and
  lets the caller feed tool results back in. Used by the agent loop.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Iterator, Optional


# ---------- Shared data classes ----------

@dataclass
class ToolCall:
    """Normalized tool call, regardless of provider."""
    id: str
    name: str
    input: dict


@dataclass
class StreamEvent:
    """One yielded item from `stream_with_tools`."""
    kind: str                     # "text" | "tool_use" | "stop" | "error"
    text: str = ""
    tool_call: Optional[ToolCall] = None
    error: str = ""
    stop_reason: str = ""         # "end_turn" | "tool_use" | "max_tokens" | ...


# ---------- Tool schema conversion ----------

def to_anthropic_tools(tools: list[dict]) -> list[dict]:
    """tools = [{name, description, parameters: <JSON Schema>}, ...] -> Anthropic format."""
    return [
        {
            "name": t["name"],
            "description": t["description"],
            "input_schema": t["parameters"],
        }
        for t in tools
    ]


def to_openai_tools(tools: list[dict]) -> list[dict]:
    """Same input -> OpenAI function-calling format."""
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t["description"],
                "parameters": t["parameters"],
            },
        }
        for t in tools
    ]


# ---------- Provider implementations ----------

class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str):
        from anthropic import Anthropic
        self.client = Anthropic(api_key=api_key)

    def available_models(self) -> dict[str, str]:
        return {
            "claude-haiku-4-5-20251001": "Haiku 4.5 — fast & cheap",
            "claude-sonnet-4-6":         "Sonnet 4.6 — best balance",
            "claude-opus-4-8":           "Opus 4.8 — hardest problems",
        }

    def stream_chat(
        self, *, messages: list[dict], system: str, model: str,
        temperature: float, max_tokens: int,
    ) -> Iterator[str]:
        with self.client.messages.stream(
            model=model, max_tokens=max_tokens, temperature=temperature,
            system=system, messages=messages,
        ) as s:
            for chunk in s.text_stream:
                yield chunk

    def stream_with_tools(
        self, *, messages: list[dict], system: str, model: str,
        temperature: float, max_tokens: int, tools: list[dict],
    ) -> Iterator[StreamEvent]:
        """Anthropic streams events of types:
            content_block_start, content_block_delta, content_block_stop, message_delta, message_stop
        We translate them to StreamEvents."""
        anthropic_tools = to_anthropic_tools(tools)
        # Anthropic expects the tool result blocks inline in a user message; the agent loop
        # is responsible for building those messages. We just send whatever we got.
        with self.client.messages.stream(
            model=model, max_tokens=max_tokens, temperature=temperature,
            system=system, messages=messages, tools=anthropic_tools,
        ) as s:
            current_tool: Optional[ToolCall] = None
            current_text = ""
            for event in s:
                t = event.type
                if t == "content_block_start":
                    block = event.content_block
                    if block.type == "tool_use":
                        current_tool = ToolCall(id=block.id, name=block.name, input={})
                elif t == "content_block_delta":
                    delta = event.delta
                    if delta.type == "text_delta":
                        current_text += delta.text
                        yield StreamEvent(kind="text", text=delta.text)
                    elif delta.type == "input_json_delta" and current_tool:
                        # Partial JSON for tool input — accumulate, but Anthropic finalizes
                        # on content_block_stop with the full dict, so we just buffer raw text.
                        current_tool.input.setdefault("_raw", "")
                        current_tool.input["_raw"] += delta.partial_json
                elif t == "content_block_stop":
                    if current_tool is not None:
                        raw = current_tool.input.pop("_raw", "")
                        if raw:
                            try:
                                current_tool.input = json.loads(raw)
                            except json.JSONDecodeError:
                                current_tool.input = {"_raw": raw}
                        yield StreamEvent(kind="tool_use", tool_call=current_tool)
                        current_tool = None
                elif t == "message_delta":
                    if event.delta.stop_reason:
                        yield StreamEvent(kind="stop", stop_reason=event.delta.stop_reason)
                elif t == "message_stop":
                    yield StreamEvent(kind="stop", stop_reason="end_turn")
                # ignore other event types


class OpenAIProvider:
    name = "openai"

    def __init__(self, api_key: str):
        from openai import OpenAI
        self.client = OpenAI(api_key=api_key)

    def available_models(self) -> dict[str, str]:
        return {
            "gpt-5":         "GPT-5 — most capable",
            "gpt-5-mini":    "GPT-5 mini — fast & cheap",
            "gpt-4.1":       "GPT-4.1 — strong baseline",
            "gpt-4.1-mini":  "GPT-4.1 mini — fastest",
            "o4-mini":       "o4-mini — reasoning",
        }

    def _convert_messages(self, messages: list[dict], system: str) -> list[dict]:
        """Anthropic-style messages [{role, content}] -> OpenAI chat format."""
        out = [{"role": "system", "content": system}] if system else []
        for m in messages:
            role = m["role"]
            content = m["content"]
            if isinstance(content, str):
                out.append({"role": role, "content": content})
            elif isinstance(content, list):
                # Tool result blocks → tool messages; tool_use → assistant tool_calls.
                if role == "user":
                    # All tool_result blocks go in one user message per OpenAI,
                    # but conventional pattern: one tool message per result.
                    for block in content:
                        if block.get("type") == "tool_result":
                            out.append({
                                "role": "tool",
                                "tool_call_id": block["tool_use_id"],
                                "content": block["content"],
                            })
                        else:
                            # Fallback: stringify unknown block
                            out.append({"role": "user", "content": str(block)})
                elif role == "assistant":
                    text_parts = []
                    tool_calls = []
                    for block in content:
                        if block.get("type") == "text":
                            text_parts.append(block["text"])
                        elif block.get("type") == "tool_use":
                            tool_calls.append({
                                "id": block["id"],
                                "type": "function",
                                "function": {
                                    "name": block["name"],
                                    "arguments": json.dumps(block["input"]),
                                },
                            })
                    msg = {"role": "assistant", "content": "".join(text_parts) or None}
                    if tool_calls:
                        msg["tool_calls"] = tool_calls
                    out.append(msg)
            else:
                out.append({"role": role, "content": str(content)})
        return out

    def stream_chat(
        self, *, messages: list[dict], system: str, model: str,
        temperature: float, max_tokens: int,
    ) -> Iterator[str]:
        oa_messages = self._convert_messages(messages, system)
        stream = self.client.chat.completions.create(
            model=model, max_tokens=max_tokens, temperature=temperature,
            messages=oa_messages, stream=True,
        )
        for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content

    def stream_with_tools(
        self, *, messages: list[dict], system: str, model: str,
        temperature: float, max_tokens: int, tools: list[dict],
    ) -> Iterator[StreamEvent]:
        oa_messages = self._convert_messages(messages, system)
        oa_tools = to_openai_tools(tools)
        stream = self.client.chat.completions.create(
            model=model, max_tokens=max_tokens, temperature=temperature,
            messages=oa_messages, tools=oa_tools, stream=True,
        )
        pending_calls: dict[int, dict] = {}   # index -> {id, name, args_raw}
        finish_reason = None
        for chunk in stream:
            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            delta = choice.delta
            if delta.content:
                yield StreamEvent(kind="text", text=delta.content)
            if delta.tool_calls:
                for tc in delta.tool_calls:
                    slot = pending_calls.setdefault(
                        tc.index, {"id": "", "name": "", "args": ""}
                    )
                    if tc.id:
                        slot["id"] = tc.id
                    if tc.function and tc.function.name:
                        slot["name"] = tc.function.name
                    if tc.function and tc.function.arguments:
                        slot["args"] += tc.function.arguments
            if choice.finish_reason:
                finish_reason = choice.finish_reason
        for slot in pending_calls.values():
            try:
                args = json.loads(slot["args"]) if slot["args"] else {}
            except json.JSONDecodeError:
                args = {"_raw": slot["args"]}
            yield StreamEvent(
                kind="tool_use",
                tool_call=ToolCall(id=slot["id"], name=slot["name"], input=args),
            )
        if finish_reason == "tool_calls":
            yield StreamEvent(kind="stop", stop_reason="tool_use")
        else:
            yield StreamEvent(kind="stop", stop_reason="end_turn")


class OllamaProvider:
    """Local models served by Ollama. No API key needed."""
    name = "ollama"

    def __init__(self, base_url: str = "http://localhost:11434"):
        self.base_url = base_url.rstrip("/")
        self._models_cache: Optional[dict[str, str]] = None

    def _list_models(self) -> dict[str, str]:
        """Hit Ollama's /api/tags. Returns {model_id: label}."""
        try:
            import requests
            r = requests.get(f"{self.base_url}/api/tags", timeout=3)
            r.raise_for_status()
            out = {}
            for m in r.json().get("models", []):
                name = m.get("name", "")
                if not name:
                    continue
                size_gb = m.get("size", 0) / 1e9
                out[name] = f"{name}  ({size_gb:.1f} GB)"
            return out
        except Exception:
            return {}

    def available_models(self) -> dict[str, str]:
        if self._models_cache is None:
            models = self._list_models()
            self._models_cache = models or self._fallback_models()
        return self._models_cache

    def refresh_models(self) -> dict[str, str]:
        self._models_cache = None
        return self.available_models()

    def _fallback_models(self) -> dict[str, str]:
        """Shown when Ollama isn't running, so the UI still has options to display."""
        return {
            "qwen2.5-coder:7b":   "qwen2.5-coder:7b  (recommended, run: ollama pull qwen2.5-coder:7b)",
            "llama3.1:8b":        "llama3.1:8b",
            "deepseek-coder-v2":  "deepseek-coder-v2",
            "codellama:13b":      "codellama:13b",
        }

    def stream_chat(
        self, *, messages: list[dict], system: str, model: str,
        temperature: float, max_tokens: int,
    ) -> Iterator[str]:
        import requests
        oa_messages = []
        if system:
            oa_messages.append({"role": "system", "content": system})
        for m in messages:
            content = m["content"]
            if isinstance(content, str):
                oa_messages.append({"role": m["role"], "content": content})
            else:
                # Best-effort: concatenate text blocks for local models
                text = "".join(
                    b.get("text", "") for b in content if b.get("type") == "text"
                )
                oa_messages.append({"role": m["role"], "content": text})
        with requests.post(
            f"{self.base_url}/api/chat",
            json={
                "model": model, "messages": oa_messages, "stream": True,
                "options": {"temperature": temperature, "num_predict": max_tokens},
            },
            stream=True, timeout=600,
        ) as r:
            r.raise_for_status()
            for line in r.iter_lines(decode_unicode=True):
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except json.JSONDecodeError:
                    continue
                msg = chunk.get("message") or {}
                if msg.get("content"):
                    yield msg["content"]
                if chunk.get("done"):
                    return

    def stream_with_tools(
        self, *, messages: list[dict], system: str, model: str,
        temperature: float, max_tokens: int, tools: list[dict],
    ) -> Iterator[StreamEvent]:
        """Ollama supports tool calls but the format is closer to OpenAI's.
        For simplicity in v1, we don't enable tool use for local models
        (their tool-call reliability is uneven). Falls back to plain streaming."""
        for text in self.stream_chat(
            messages=messages, system=system, model=model,
            temperature=temperature, max_tokens=max_tokens,
        ):
            yield StreamEvent(kind="text", text=text)
        yield StreamEvent(kind="stop", stop_reason="end_turn")


# ---------- Factory ----------

def get_provider(name: str, *, api_key: str = "", base_url: str = "") -> object:
    """Return the provider instance matching `name`. Unknown names raise ValueError."""
    name = name.lower()
    if name == "anthropic":
        if not api_key:
            raise ValueError("Anthropic provider requires an API key.")
        return AnthropicProvider(api_key=api_key)
    if name == "openai":
        if not api_key:
            raise ValueError("OpenAI provider requires an API key.")
        return OpenAIProvider(api_key=api_key)
    if name == "ollama":
        return OllamaProvider(base_url=base_url or "http://localhost:11434")
    raise ValueError(f"Unknown provider: {name}")