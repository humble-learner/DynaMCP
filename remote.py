from mcp.server.fastmcp import FastMCP
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import Scope, Receive, Send
from datetime import datetime
from typing import Callable, Dict, Any, List
from contextlib import asynccontextmanager
import logging
import mcp.types as types
from mcp.server.fastmcp.tools import Tool
from user_tool import get_user_tools_for_mcp, user_tool_manager
from mcp.server.transport_security import TransportSecuritySettings
from urllib.parse import parse_qs
import re
from connection_config import ConfigManager
from async_mysql import AsyncMySQL
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

from expiringdict import ExpiringDict
import asyncio

max_seconds = 1800

# In-memory session tracking (replaces Redis)
_session_tracker = ExpiringDict(max_len=10000, max_age_seconds=max_seconds)


async def verify_mcp_token(token: str) -> str | None:
    """Look up user_id by MCP token. Returns None if invalid."""
    try:
        config = ConfigManager()
        mysql_client = AsyncMySQL(config.get('database'))
        verify_sql = config.get('sql.verify_token')
        result = await mysql_client.execute_query(verify_sql, (token,))
        await mysql_client.close()
        if result and len(result) > 0:
            return result[0].get('user_id')
        return None
    except Exception as e:
        logger.error(f"Token verification failed: {e}")
        return None

@asynccontextmanager
async def lifespan(app):
    yield
    # Shutdown order: user tools -> MySQL connection pool
    try:
        await user_tool_manager.close()
    except Exception as e:
        logger.warning(f"Error closing user_tool_manager: {e}")
    try:
        await AsyncMySQL.shutdown()
    except Exception as e:
        logger.warning(f"Error shutting down MySQL: {e}")
    logger.info("All connections closed")


class DynamicFastMCP(FastMCP):
    def __init__(self, *args, **kwargs):
        if 'transport_security' not in kwargs:
            kwargs['transport_security'] = TransportSecuritySettings(
                enable_dns_rebinding_protection=False,
            )

        super().__init__(*args, **kwargs) 

        self._tool_manager._tools = {} #Dict[str, types.Tool]
    

    def add_tool_func(self, tool_func: Callable, name: str = None, description: str = None):
        """Register a tool function at runtime"""
        tool_name = name or tool_func.__name__
        try:
            new_tool: types.Tool = Tool.from_function(
                tool_func, name=tool_name, description=description
            )
            self._tool_manager._tools[tool_name] = new_tool
            logging.debug(f"Successfully registered tool: {tool_name}")
        except Exception as e:
            logging.error(f"ERROR registering tool {tool_name}: {e}")
            self._tool_manager._tools[tool_name] = types.Tool(
                name=tool_name,
                description="Registration failed.",
                parameters=types.Schema(type="object", properties={})
            )

_instances = ExpiringDict(max_len=10000, max_age_seconds=max_seconds)


async def create_user_instance(user_id: str) -> FastMCP:
    """Dynamically create a FastMCP instance by user ID"""
    app = DynamicFastMCP(name=f"DynamicInstance-{user_id}")

    tools_to_register: List[Dict[str, Any]] = await get_user_tools_for_mcp(userid=user_id)
    logging.debug(f"tools_to_register: {tools_to_register}")
    
    for func in tools_to_register:
        logging.debug(f"func: {func}")
        app.add_tool_func(func["fun"], name=func["tool_name"], description=func["func_desctiption"])
    logging.debug(f"[INFO] Created new instance: {user_id}")
    return app

class UserBasedSSEHandler:

    _user_instance = {}
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        user_id = None
        client_ip = "unknown"
        try:
            if scope.get("client"):
                client_ip, client_port = scope["client"]
                logger.debug(f"Client IP: {client_ip}, Port: {client_port}")

            # Extract token from headers (supports Authorization: Bearer <token> or token header)
            token = None
            for header_name, header_value in scope.get("headers", []):
                header_key = header_name.lower()
                if header_key == b"authorization":
                    auth_value = header_value.decode("utf-8")
                    if auth_value.startswith("Bearer "):
                        token = auth_value[7:].strip()
                elif header_key == b"token":
                    token = header_value.decode("utf-8").strip()
                logger.debug(f"Checking header: {header_name} = {header_value}")

            if not token:
                response = JSONResponse({"error": "Missing token in headers"}, status_code=401)
                await response(scope, receive, send)
                return

            # Look up user_id by token
            user_id = await verify_mcp_token(token)
            if not user_id:
                response = JSONResponse({"error": "Invalid or expired token"}, status_code=401)
                await response(scope, receive, send)
                return

            logger.info(f"New connection - User ID: {user_id}, Client IP: {client_ip}, Path: {scope.get('path')}")

            if scope["path"] == "/sse" and scope["method"] == "GET":
                await self._handle_sse_connection(user_id, scope, receive, send)
            elif scope["path"] == "/messages/" and scope["method"] == "POST":
                await self._handle_message_request(user_id, scope, receive, send)
            else:
                response = JSONResponse({"error": "Not found"}, status_code=404)
                await response(scope, receive, send)
        except asyncio.CancelledError:
            logger.info(f"Connection cancelled for user: {user_id}")
        except Exception as e:
            logger.error(f"Unhandled error for user {user_id}: {e}", exc_info=True)
            # Try to return error response if connection is still available
            try:
                response = JSONResponse({"error": "Internal server error"}, status_code=500)
                await response(scope, receive, send)
            except Exception:
                pass


    async def _handle_sse_connection(self, user_id: str, scope: Scope, receive: Receive, send: Send):
        session_id = None
        response_started = False
        client_disconnected = False
        session_cleaned_up = False

        async def cleanup_session():
            nonlocal session_cleaned_up
            if session_cleaned_up or not session_id:
                return
            session_cleaned_up = True
            try:
                self._decrease_sse_connection_count(session_id)
            except Exception as e:
                logger.warning(f"Error in _decrease_sse_connection_count: {e}")
            try:
                session_key = f"{user_id}_{session_id}"
                if session_key in _session_tracker:
                    del _session_tracker[session_key]
            except Exception as e:
                logger.warning(f"Error cleaning session tracker: {e}")

        try:
            app_instance = await create_user_instance(user_id)
            sse_app = app_instance.sse_app()
            _user_instance = {'mcp': app_instance, 'sse': sse_app}
        except Exception as e:
            logger.error(f"Failed to create instance for user {user_id}: {e}", exc_info=True)
            response = JSONResponse({"error": "Failed to initialize user session"}, status_code=500)
            await response(scope, receive, send)
            return

        async def tracked_receive():
            nonlocal client_disconnected
            message = await receive()
            logger.debug(f"Got event: {message.get('type')}")

            if message.get('type') == 'http.disconnect':
                client_disconnected = True
                logger.info(f"SSE client disconnected for user: {user_id}")
                await cleanup_session()
            return message

        async def tracked_send(message: Dict[str, Any]) -> None:
            nonlocal session_id, response_started

            msg_type = message.get('type')

            # Prevent duplicate http.response.start after disconnect
            if msg_type == 'http.response.start':
                if response_started:
                    logger.debug("Ignoring duplicate http.response.start (SSE already streaming)")
                    return
                response_started = True

            # Ignore body messages after client disconnect
            if msg_type == 'http.response.body' and client_disconnected:
                logger.debug("Ignoring http.response.body after client disconnect")
                return

            if msg_type == 'http.response.body':
                if session_id:
                    self._refresh_user_ttl(session_id)
                    _session_tracker[f"{user_id}_{session_id}"] = datetime.now().strftime("%Y/%m/%d %H:%M:%S")
                body = message.get('body', b'')
                if body:
                    try:
                        text = body.decode('utf-8')
                        events = text.strip().split('\n\n')
                        for event in events:
                            lines = event.strip().split('\n')
                            event_type = None
                            data = None
                            for line in lines:
                                if line.startswith('event:'):
                                    event_type = line[6:].strip()
                                elif line.startswith('data:'):
                                    data = line[5:].strip()

                            if event_type == 'endpoint' and data and 'session_id=' in data:
                                match = re.search(r'session_id=([a-f0-9]{32})', data)
                                if match:
                                    session_id = match.group(1)
                                    logger.info(f"✅ Captured SSE session_id from response: {session_id}")
                                    _instances[session_id] = _user_instance
                                    _session_tracker[f"{user_id}_{session_id}"] = datetime.now().strftime("%Y/%m/%d %H:%M:%S")
                    except Exception as e:
                        logger.error(f"❌ Error parsing SSE response body: {e}")

            await send(message)

        try:
            await sse_app(scope, tracked_receive, tracked_send)
        except asyncio.CancelledError:
            logger.info(f"SSE connection cancelled for user: {user_id}")
        except RuntimeError as e:
            if client_disconnected and "Expected ASGI message" in str(e):
                logger.debug(f"SSE stream ended after client disconnect: {e}")
            else:
                logger.error(f"SSE connection RuntimeError for user {user_id}: {e}", exc_info=True)
        except Exception as e:
            logger.error(f"SSE connection failed for user {user_id}: {e}", exc_info=True)
        finally:
            await cleanup_session()


    async def _handle_message_request(self, user_id: str, scope: Scope, receive: Receive, send: Send):
        try:
            query_string = scope.get("query_string", b"").decode("utf-8")
            query_params = parse_qs(query_string)
            session_id_list = query_params.get("session_id", [])
            session_id = session_id_list[0] if session_id_list else None
            if session_id not in _instances:
                await send({
                    "type": "http.response.start",
                    "status": 404,
                    "headers": [
                        (b"content-type", b"application/json"),
                    ],
                })
                response_body = {"message": "User session not initialized. Please start the session."}
                await send({
                    "type": "http.response.body",
                    "body": f'{response_body}'.encode('utf-8'),
                    "more_body": False
                })
                return

            self._refresh_user_ttl(session_id)
            _session_tracker[f"{user_id}_{session_id}"] = datetime.now().strftime("%Y/%m/%d %H:%M:%S")
            sse_app = _instances[session_id]['sse']

            await sse_app(scope, receive, send)
        except asyncio.CancelledError:
            logger.info(f"Message request cancelled for user: {user_id}")
        except Exception as e:
            logger.error(f"Message request failed for user {user_id}: {e}", exc_info=True)
            try:
                response = JSONResponse({"error": "Internal server error"}, status_code=500)
                await response(scope, receive, send)
            except Exception:
                pass
    
    def _decrease_sse_connection_count(self, key: str):
        """Decrease SSE connection count; clean up instance if zero"""
        logger.debug(f"Decreasing SSE connection count for user: {key}")
        if key and key in _instances:
            del _instances[key]
        else:
            logger.debug(f"Key {key} not found in instances, skip deletion")
        
                    
    def _refresh_user_ttl(self, key: str):
        if key in _instances:
            _instances[key] = _instances[key]
            

sse_handler = UserBasedSSEHandler()

async def health_check(request: Request):
    return JSONResponse({"status": "ok"})

async def list_instances(request: Request):
    return JSONResponse({
        "instances": {key: _instances.ttl(key) for key in _instances._safe_keys()},
        "sse_connections": list(_session_tracker.keys())
    })

routes = [
    Route("/sse", sse_handler, methods=["GET"]),
    Route("/messages/", sse_handler, methods=["POST"]),
    Route("/health", health_check),
    Route("/instances", list_instances),
]

app = Starlette(routes=routes, lifespan=lifespan)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8009, log_level="debug")
