"""agentring "Call Me" MCP client (ULTRON v0.6.0).

Original implementation against the documented hosted MCP endpoint
(mutonby/agentring, Apache-2.0): Streamable HTTP JSON-RPC at
https://agentring.io/mcp with Authorization: Bearer <key>. Methods:
initialize (returns Mcp-Session-Id header, sent back on later calls),
ping, tools/list, tools/call. Tools: send_message, get_replies,
call (blocks until the call ends), status. Long calls may answer
with text/event-stream keep-alives; both JSON and SSE are parsed.

The API key comes only from backend/.env (AGENTRING_API_KEY), is
never logged/returned, and reason/context/text are redacted and
capped before anything leaves the PC.
"""
import json
import re
from urllib.parse import urlparse

import httpx

from ..config import env_key
from ..security.permissions import redact

DEFAULT_MCP_URL = "https://agentring.io/mcp"
ATTRIBUTION = ("Call Me by agentring (mutonby/agentring, Apache-2.0) — "
               "free plan: 1 phone, 10 call minutes/month, "
               "100 messages/day.")
MAX_REASON = 500
MAX_CONTEXT = 1500
MAX_TEXT = 1000


class CallMeError(Exception):
    def __init__(self, message, code="callme_error"):
        super().__init__(message)
        self.code = code


def mcp_url():
    url = (env_key("AGENTRING_MCP_URL") or DEFAULT_MCP_URL).strip()
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise CallMeError(
            "AGENTRING_MCP_URL must be an https URL, Sir.",
            code="bad_url")
    return url


def api_key():
    return env_key("AGENTRING_API_KEY")


def configured():
    return bool(api_key())


def clean_outgoing(text, cap):
    """Redact secret-looking material and cap length before sending.
    Context is built by ULTRON from the task only — never memory."""
    cleaned = redact(str(text or ""))
    # redact() already handles sk- keys and key=value secrets; also
    # strip long bearer-ish tokens that might be pasted by accident.
    cleaned = re.sub(r"\b[A-Za-z0-9_\-]{32,}\b", "[redacted]", cleaned)
    return " ".join(cleaned.split())[:cap]


def parse_sse(text):
    """text/event-stream body -> last JSON-RPC message dict with a
    result/error (keep-alive comments/pings are skipped)."""
    found = None
    for line in (text or "").splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        payload = line[len("data:"):].strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            data = json.loads(payload)
        except ValueError:
            continue
        if isinstance(data, dict) and ("result" in data
                                       or "error" in data):
            found = data
    if found is None:
        raise CallMeError("agentring sent an unreadable event stream, Sir.")
    return found


def parse_response(response):
    content_type = (response.headers.get("content-type") or "").lower()
    if "text/event-stream" in content_type:
        return parse_sse(response.text)
    try:
        data = response.json()
    except ValueError:
        # Some servers stream SSE without the header.
        if "data:" in (response.text or ""):
            return parse_sse(response.text)
        raise CallMeError("agentring returned a non-JSON reply, Sir.")
    if not isinstance(data, dict):
        raise CallMeError("agentring returned an unexpected reply, Sir.")
    return data


class AgentringClient:
    """One MCP session. ``client_factory(timeout)`` injectable for tests."""

    def __init__(self, key=None, url=None, client_factory=None):
        self._key = key if key is not None else api_key()
        self._url = url or mcp_url()
        if urlparse(self._url).scheme != "https":
            raise CallMeError("agentring MCP URL must be https, Sir.",
                              code="bad_url")
        self._factory = client_factory
        self.session_id = None
        self._next_id = 0

    def _http(self, timeout):
        if self._factory is not None:
            return self._factory(timeout)
        return httpx.Client(timeout=timeout)

    def _headers(self):
        headers = {"Authorization": f"Bearer {self._key}",
                   "Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream"}
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        return headers

    def _rpc(self, method, params=None, timeout=30.0, notify=False):
        if not self._key:
            raise CallMeError(
                "Call Me is not set up yet, Sir: run "
                "setup-agentring.bat to save your agentring API key "
                "(from agentring.io) into backend/.env. Never paste "
                "the key in chat.", code="not_configured")
        self._next_id += 1
        body = {"jsonrpc": "2.0", "method": method,
                "params": params or {}}
        if not notify:
            body["id"] = self._next_id
        try:
            with self._http(timeout) as client:
                response = client.post(self._url, headers=self._headers(),
                                       json=body)
        except httpx.HTTPError as e:
            raise CallMeError(
                f"Could not reach agentring, Sir (offline?): {e}",
                code="network")
        session = response.headers.get("mcp-session-id") \
            or response.headers.get("Mcp-Session-Id")
        if session:
            self.session_id = session
        if response.status_code in (401, 403):
            raise CallMeError(
                "agentring rejected the API key, Sir. Run "
                "setup-agentring.bat again with a fresh key from "
                "agentring.io.", code="auth")
        if response.status_code >= 400:
            raise CallMeError(
                f"agentring returned HTTP {response.status_code}, Sir.",
                code="http")
        if notify:
            return {}
        data = parse_response(response)
        if data.get("error"):
            error = data["error"]
            message = error.get("message") if isinstance(error, dict) \
                else str(error)
            raise CallMeError(f"agentring error, Sir: {message}",
                              code="rpc_error")
        return data.get("result") or {}

    def initialize(self):
        result = self._rpc("initialize", {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "ULTRON", "version": "0.6.0"}})
        try:
            self._rpc("notifications/initialized", notify=True)
        except CallMeError:
            pass  # some servers do not want the notification
        return result

    def ping(self):
        return self._rpc("ping")

    def list_tools(self):
        return self._rpc("tools/list")

    def call_tool(self, name, arguments=None, timeout=30.0):
        result = self._rpc("tools/call",
                           {"name": name, "arguments": arguments or {}},
                           timeout=timeout)
        return _tool_text(result)

    # ------------------------------------------------------------ tools
    def send_message(self, text, reply_to=None):
        args = {"text": clean_outgoing(text, MAX_TEXT)}
        if reply_to:
            args["reply_to"] = str(reply_to)[:100]
        return self.call_tool("send_message", args)

    def get_replies(self, wait_s=None):
        args = {}
        if wait_s is not None:
            args["wait_s"] = max(0, min(120, int(wait_s)))
        return self.call_tool("get_replies", args,
                              timeout=(args.get("wait_s", 0) + 30))

    def status(self):
        return self.call_tool("status", {})

    def call(self, reason, context=None, urgent=None, caller_name=None,
             voice=None, timeout=900.0):
        """Phone Sir; blocks until the call ends (run in a thread)."""
        args = {"reason": clean_outgoing(reason, MAX_REASON)}
        if context:
            args["context"] = clean_outgoing(context, MAX_CONTEXT)
        if urgent is not None:
            args["urgent"] = bool(urgent)
        if caller_name:
            args["caller_name"] = clean_outgoing(caller_name, 60)
        if voice:
            args["voice"] = clean_outgoing(voice, 60)
        return self.call_tool("call", args, timeout=timeout)


def _tool_text(result):
    """MCP tool result -> plain text (content blocks joined)."""
    if isinstance(result, str):
        return result
    if not isinstance(result, dict):
        return str(result or "")
    if result.get("isError"):
        raise CallMeError(
            "agentring tool failed, Sir: "
            + _content_text(result)[:300], code="tool_error")
    structured = result.get("structuredContent")
    text = _content_text(result)
    if structured is not None and not text:
        return json.dumps(structured)
    return text


def _content_text(result):
    parts = []
    for block in result.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text") or ""))
    return "\n".join(p for p in parts if p).strip()
