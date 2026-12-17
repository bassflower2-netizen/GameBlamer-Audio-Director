"""Remote ElevenCreative MCP adapter. Auth uses the SDK's OAuth/PKCE flow."""
import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import queue
import threading
from urllib.parse import parse_qs, urlsplit
import webbrowser

SERVER = "https://api.elevenlabs.io/v1/mcp-creative"
CLIENT_METADATA_URL = "https://cdn.jsdelivr.net/gh/bassflower2-netizen/GameBlamer-Audio-Director@main/oauth-client-v3.json"
CALLBACK_PORT = 42173


class MemoryTokens:
    """Credentials live only in process memory, not in the project/cache."""
    tokens = None
    client_info = None

    async def get_tokens(self):
        return self.tokens

    async def set_tokens(self, tokens):
        self.tokens = tokens

    async def get_client_info(self):
        return self.client_info

    async def set_client_info(self, client_info):
        self.client_info = client_info


# Reuse authorization within this process, never persist credentials to disk.
TOKEN_STORAGE = MemoryTokens()

async def check_client_metadata():
    """Fail before opening the browser if the public CIMD URL is not usable."""
    import httpx
    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
        response = await client.get(CLIENT_METADATA_URL, headers={"Accept": "application/json"})
    response.raise_for_status()
    content_type = response.headers.get("content-type", "")
    if content_type.split(";", 1)[0].strip().lower() != "application/json":
        raise ValueError(f"OAuth client metadata has incorrect Content-Type: {content_type}. Expected application/json.")
    validate_client_metadata(content_type, response.json())


def validate_client_metadata(content_type, metadata):
    if content_type.split(";", 1)[0].strip().lower() != "application/json":
        raise ValueError(f"OAuth client metadata has incorrect Content-Type: {content_type}. Expected application/json.")
    if not isinstance(metadata, dict) or metadata.get("client_id") != CLIENT_METADATA_URL:
        raise ValueError("OAuth client metadata ID does not match the application")
    if metadata.get("redirect_uris") != [f"http://127.0.0.1:{CALLBACK_PORT}/callback"]:
        raise ValueError("OAuth client metadata has an incorrect redirect URI")


@asynccontextmanager
async def connect(log=print):
    from mcp import ClientSession
    from mcp.client.auth import OAuthClientProvider
    from mcp.client.streamable_http import streamablehttp_client
    from mcp.shared.auth import OAuthClientMetadata

    log("Prüfe öffentliches OAuth-Client-Dokument …")
    await check_client_metadata()
    log("OAuth-Client-Dokument bestätigt (application/json).")
    replies = queue.Queue()

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            parts = urlsplit(self.path)
            if parts.path != "/callback":
                self.send_error(404)
                return
            data = parse_qs(parts.query)
            if not data.get("code") and not data.get("error"):
                self.send_error(400)
                return
            replies.put(data)
            body = b"ElevenLabs authorization response received. Return to GameBlamer Audio Director."
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    # The URI must exactly match the published OAuth client metadata.
    # Do not silently choose another port if one is in use.
    try:
        server = HTTPServer(("127.0.0.1", CALLBACK_PORT), Callback)
    except OSError as exc:
        raise ValueError(f"OAuth callback port {CALLBACK_PORT} is occupied. Close other Audio Director instances.") from exc
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    uri = f"http://127.0.0.1:{CALLBACK_PORT}/callback"

    async def redirect(url):
        if urlsplit(url).scheme != "https":
            raise ValueError("OAuth authorization endpoint must use HTTPS")
        log("ElevenLabs-Anmeldung im Browser: Konto und Workspace bestätigen.")
        if not webbrowser.open(url):
            raise ValueError("Browser konnte nicht geöffnet werden")

    async def callback():
        data = await asyncio.to_thread(replies.get, True, 300)
        if data.get("error"):
            raise ValueError("ElevenLabs authorization declined")
        return data["code"][0], data.get("state", [None])[0]

    try:
        provider = OAuthClientProvider(
            server_url=SERVER,
            client_metadata=OAuthClientMetadata(
                client_name="GameBlamer Audio Director", redirect_uris=[uri],
                token_endpoint_auth_method="none", grant_types=["authorization_code", "refresh_token"],
                response_types=["code"]),
            storage=TOKEN_STORAGE, redirect_handler=redirect, callback_handler=callback,
            client_metadata_url=CLIENT_METADATA_URL)
        log("Verbinde mit ElevenCreative MCP (OAuth/CIMD) …")
        async with streamablehttp_client(SERVER, auth=provider, sse_read_timeout=300) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                log("MCP-Sitzung initialisiert.")
                adapter = CreativeMCP(session)
                await adapter.discover()
                log("ElevenCreative-Tools verfügbar.")
                yield adapter
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def unpack(result):
    if result.isError:
        raise ValueError("ElevenCreative tool rejected the request")
    data = result.structuredContent
    if not isinstance(data, dict):
        for item in result.content:
            if getattr(item, "type", None) == "text":
                try:
                    candidate = json.loads(item.text)
                except (ValueError, TypeError):
                    continue
                if isinstance(candidate, dict):
                    data = candidate
                    break
    if not isinstance(data, dict):
        raise ValueError("Unexpected ElevenCreative response")
    if data.get("error") or data.get("error_message"):
        raise ValueError("ElevenCreative reported an error")
    if isinstance(data.get("result"), dict) and len(data) == 1:
        return data["result"]
    return data


class CreativeMCP:
    REQUIRED = ("creative_generate_in_flow", "creative_run_flow_nodes", "creative_get_flow_run_status")

    def __init__(self, session):
        self.session = session
        self.names = {}

    async def discover(self):
        cursor = None
        available = []
        while True:
            result = await self.session.list_tools(cursor=cursor) if cursor else await self.session.list_tools()
            available += [t.name for t in result.tools]
            cursor = result.nextCursor
            if not cursor:
                break
        for expected in self.REQUIRED:
            matches = [name for name in available if name == expected or name.endswith("__" + expected)]
            if len(matches) != 1:
                raise ValueError(f"ElevenCreative MCP tool missing or ambiguous: {expected}")
            self.names[expected] = matches[0]

    async def call(self, name, args):
        result = await self.session.call_tool(self.names[name], args,
                                              read_timeout_seconds=timedelta(seconds=180))
        return unpack(result)

    async def quote(self, request):
        args = {k: v for k, v in request.items() if k != "provider"}
        data = await self.call("creative_generate_in_flow", {
            **args, "estimate_only": True, "context": "Audio drama asset; estimate only"})
        quote = data.get("estimate")
        if not isinstance(quote, dict) or quote.get("blocking_errors"):
            raise ValueError("No unblocked credit estimate returned")
        if quote.get("generations_count") != 1:
            raise ValueError("Estimate must cover exactly one generation")
        flow, node = data.get("flow_id"), data.get("node_id")
        if not isinstance(flow, str) or not flow or not isinstance(node, str) or not node:
            raise ValueError("Estimate has no reusable flow/node")
        return {"credits": quote["credits"], "flow_id": flow, "node_id": node}

    async def start(self, quote):
        data = await self.call("creative_run_flow_nodes", {
            "flow_id": quote["flow_id"], "node_ids": [quote["node_id"]],
            "generations_count": 1, "context": "Approved audio drama asset"})
        sessions = data.get("session_ids") or ([data["session_id"]] if data.get("session_id") else [])
        if len(sessions) != 1 or not isinstance(sessions[0], str):
            raise ValueError("Generation could not be identified; do not retry")
        return {"flow_id": quote["flow_id"], "session_ids": sessions}

    async def finish(self, receipt, *, max_wait=900, sleep=asyncio.sleep):
        waited = 0
        while waited <= max_wait:
            data = await self.call("creative_get_flow_run_status", receipt)
            if data.get("has_failures"):
                raise ValueError("Generation failed; reconcile charge in ElevenLabs, no automatic retry")
            if data.get("all_completed"):
                items = data.get("generations", [])
                if len(items) != 1:
                    raise ValueError("Cannot reconcile generation count")
                item = items[0]
                price = item.get("price")
                if not isinstance(price, dict) or price.get("credits") is None:
                    raise ValueError("No actual charge returned; keep reservation")
                url, generation = item.get("content_url"), item.get("id")
                if not url or not generation:
                    raise ValueError("Completed generation missing media or receipt")
                return {"url": url, "generation_id": generation, "credits": price["credits"]}
            delay = data.get("poll_after_seconds") or 3
            if not isinstance(delay, (int, float)):
                delay = 3
            delay = min(30, max(1, delay))
            await sleep(delay)
            waited += delay
        raise TimeoutError("Generation still pending; resume later without restarting it")

    async def download(self, result, destination):
        import httpx
        url = result["url"]
        if urlsplit(url).scheme != "https":
            raise ValueError("Media download must be HTTPS")
        # No OAuth credentials on the separately signed media request.
        async with httpx.AsyncClient(follow_redirects=False, timeout=60) as client:
            for _ in range(5):
                async with client.stream("GET", url) as response:
                    if response.is_redirect:
                        url = str(response.url.join(response.headers["location"]))
                        if urlsplit(url).scheme != "https":
                            raise ValueError("Unsafe media redirect")
                        continue
                    response.raise_for_status()
                    size = 0
                    with Path(destination).open("wb") as file:
                        async for chunk in response.aiter_bytes():
                            size += len(chunk)
                            if size > 200 * 1024 * 1024:
                                raise ValueError("Audio exceeds 200 MiB download limit")
                            file.write(chunk)
                    if size == 0:
                        raise ValueError("Empty audio")
                    return
            raise ValueError("Too many media redirects")
