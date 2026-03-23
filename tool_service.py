from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, Header, HTTPException
from typing import List, Dict, Any
import logging
import json
import base64
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from pydantic import BaseModel, Field
from user_tool import user_tool, update_user_tool, verify_user_tool_access
from system_tool import get_system_tools
from create_tool_manager import create_user_tool, get_user_created_tools, get_user_created_tool, create_tool_manager
import asyncio
from fastapi.middleware.cors import CORSMiddleware
from connection_config import ConfigManager
from async_mysql import AsyncMySQL

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

TOKEN_EXPIRE_HOURS = 12
TOKEN_SECRET = os.getenv("AUTH_TOKEN_SECRET", "dev-only-secret-change-in-production")

# Global database connection pool
_global_mysql_client: AsyncMySQL | None = None


def get_global_mysql_client() -> AsyncMySQL:
    """Get the global MySQL client singleton"""
    global _global_mysql_client
    if _global_mysql_client is None:
        _global_mysql_client = AsyncMySQL()
    return _global_mysql_client


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize and release global MySQL connection pool during app lifecycle."""
    global _global_mysql_client
    if _global_mysql_client is None:
        _global_mysql_client = AsyncMySQL()
        await _global_mysql_client.initialize(ConfigManager().get('database'))
        logger.info("Global MySQL connection pool initialized")

    try:
        yield
    finally:
        if _global_mysql_client is not None:
            await _global_mysql_client.close()
            _global_mysql_client = None
            logger.info("Global MySQL connection pool closed")


app = FastAPI(
    title="Tool Service",
    description="Backend service for user tools and system tools",
    lifespan=lifespan,
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Should be restricted to specific domains in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AuthCredentials(BaseModel):
    email: str = Field(min_length=5, max_length=128, pattern=r"^[\w\.-]+@[\w\.-]+\.\w+$")
    password: str = Field(min_length=6, max_length=128)


class LoginCredentials(BaseModel):
    email: str = Field(min_length=5, max_length=128, pattern=r"^[\w\.-]+@[\w\.-]+\.\w+$")
    password: str = Field(min_length=6, max_length=128)


class ChangePasswordRequest(BaseModel):
    email: str = Field(min_length=5, max_length=128, pattern=r"^[\w\.-]+@[\w\.-]+\.\w+$")
    old_password: str = Field(min_length=6, max_length=128)
    new_password: str = Field(min_length=6, max_length=128)


def hash_password(password: str, salt_hex: str) -> str:
    salt = bytes.fromhex(salt_hex)
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200000).hex()


def encode_token(user_id: str) -> tuple[str, str]:
    expires_at = datetime.now(timezone.utc) + timedelta(hours=TOKEN_EXPIRE_HOURS)
    payload = f"{user_id}|{int(expires_at.timestamp())}"
    signature = hmac.new(TOKEN_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    token_data = f"{payload}|{signature}".encode("utf-8")
    token = base64.urlsafe_b64encode(token_data).decode("utf-8").rstrip("=")
    return token, expires_at.isoformat()


async def decode_token(token: str) -> str:
    try:
        token_padded = token + "=" * (-len(token) % 4)
        decoded = base64.urlsafe_b64decode(token_padded.encode("utf-8")).decode("utf-8")
        user_id, expires_ts, signature = decoded.split("|")
        payload = f"{user_id}|{expires_ts}"
        expected_signature = hmac.new(
            TOKEN_SECRET.encode("utf-8"),
            payload.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(signature, expected_signature):
            raise ValueError("Invalid signature")
        if int(expires_ts) < int(datetime.now(timezone.utc).timestamp()):
            raise ValueError("Token expired")

        # Verify user exists
        mysql_client = get_global_mysql_client()
        check_user_sql = ConfigManager().get('sql.check_user')
        user = await mysql_client.execute_query(check_user_sql, (user_id,))
        if not user or len(user) == 0:
            raise ValueError("User not found")

        return user_id
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=f"Invalid token: {exc}") from exc


def ensure_user_match(current_user_id: str, request_user_id: str) -> None:
    if current_user_id != request_user_id:
        raise HTTPException(status_code=403, detail="Forbidden: user_id mismatch")


async def get_current_user(authorization: str | None = Header(default=None)) -> str:
    if not authorization:
        raise HTTPException(status_code=401, detail="Missing Authorization header")
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Invalid Authorization header")
    token = authorization.replace("Bearer ", "", 1).strip()
    if not token:
        raise HTTPException(status_code=401, detail="Missing token")
    return await decode_token(token)


async def get_user_role(user_id: str) -> str:
    """Get user role"""
    mysql_client = get_global_mysql_client()
    config = ConfigManager()
    sql = config.get('sql.admin_get_user_role')
    result = await mysql_client.execute_query(sql, (user_id,))
    if result and len(result) > 0:
        return result[0].get('role', 'user')
    return 'user'


async def require_admin(current_user_id: str = Depends(get_current_user)) -> str:
    """FastAPI dependency: require admin role"""
    role = await get_user_role(current_user_id)
    if role != 'admin':
        raise HTTPException(status_code=403, detail="Admin access required")
    return current_user_id


# MySQL authentication functions
async def get_auth_mysql_client():
    """Get MySQL client for authentication"""
    config = ConfigManager()
    mysql_client = AsyncMySQL()
    await mysql_client.initialize(config.get('database'))
    return mysql_client


async def check_email_exists(email: str) -> bool:
    """Check if email is already registered"""
    mysql_client = await get_auth_mysql_client()
    try:
        check_sql = ConfigManager().get('sql.auth_check_email_exists')
        result = await mysql_client.execute_query(check_sql, (email,))
        return result is not None and len(result) > 0
    finally:
        await mysql_client.close()


async def create_user_with_email(email: str, password: str) -> str:
    """Create a new user by email, returns generated user_id"""
    import uuid
    salt = secrets.token_hex(16)
    password_hash = hash_password(password, salt)
    # Generate user_id using short UUID format
    user_id = f"user_{uuid.uuid4().hex[:16]}"

    mysql_client = await get_auth_mysql_client()
    try:
        register_sql = ConfigManager().get('sql.auth_register')
        await mysql_client.execute(register_sql, (user_id, email, password_hash, salt, 'user'))
        logger.info(f"User {user_id} created with email {email}")

        # Generate and insert token into user_tokens table
        token_value = str(uuid.uuid4())
        expires_at = datetime.now() + timedelta(days=30)
        insert_token_sql = ConfigManager().get('sql.insert_token')
        await mysql_client.execute(insert_token_sql, (user_id, token_value, expires_at))
        logger.info(f"Token created for user {user_id}")

        return user_id
    except Exception as e:
        logger.error(f"Error creating user with email {email}: {e}")
        raise
    finally:
        await mysql_client.close()


async def verify_user_by_email(email: str, password: str) -> tuple[bool, str | None]:
    """Verify user credentials in MySQL, returns (is_valid, user_id)"""
    mysql_client = await get_auth_mysql_client()
    try:
        check_sql = ConfigManager().get('sql.auth_check_user_by_email')
        result = await mysql_client.execute_query(check_sql, (email,))

        if not result or len(result) == 0:
            return False, None

        user_data = result[0]
        user_id = user_data.get('user_id')
        stored_hash = user_data.get('password_hash')
        salt = user_data.get('salt')
        is_active = user_data.get('is_active', 1)

        # Check if account is active
        if not is_active or is_active == 0:
            logger.warning(f"User {user_id} is not active")
            return False, user_id

        # Verify password
        computed_hash = hash_password(password, salt)
        is_valid = hmac.compare_digest(computed_hash, stored_hash)

        if is_valid:
            # Update last login time
            update_login_sql = ConfigManager().get('sql.auth_update_login_time')
            await mysql_client.execute(update_login_sql, (user_id,))

        return is_valid, user_id if is_valid else None
    finally:
        await mysql_client.close()


@app.get("/")
async def read_root(current_user_id: str = Depends(get_current_user)):
    """API root endpoint (requires authentication)"""
    return {
        "message": "Welcome to Tool Service API",
        "user_id": current_user_id
    }


@app.post("/auth/register", response_model=Dict[str, Any])
async def register(auth_data: AuthCredentials):
    """User registration - register with email, backend generates user_id and token"""
    try:
        # Check if email is already registered
        if await check_email_exists(auth_data.email):
            raise HTTPException(status_code=409, detail="Email already registered")

        # Create user in MySQL (auto-generates user_id and token)
        user_id = await create_user_with_email(auth_data.email, auth_data.password)

        return {
            "message": "User registered successfully",
            "user_id": user_id,
            "email": auth_data.email
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Registration error for {auth_data.email}: {e}")
        raise HTTPException(status_code=500, detail="Registration failed")


@app.post("/auth/login", response_model=Dict[str, Any])
async def login(auth_data: LoginCredentials):
    """User login - login with email"""
    try:
        # Verify user in MySQL
        is_valid, user_id = await verify_user_by_email(auth_data.email, auth_data.password)

        if not is_valid:
            raise HTTPException(status_code=401, detail="Invalid credentials")

        # Generate API token
        token, expires_at = encode_token(user_id)
        logger.info(f"User {user_id} logged in successfully with email {auth_data.email}")

        # Get user role
        role = await get_user_role(user_id)

        return {
            "access_token": token,
            "token_type": "bearer",
            "expires_at": expires_at,
            "user_id": user_id,
            "email": auth_data.email,
            "role": role
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Login error for {auth_data.email}: {e}")
        raise HTTPException(status_code=500, detail="Login failed")


@app.get("/auth/me", response_model=Dict[str, Any])
async def auth_me(current_user_id: str = Depends(get_current_user)):
    role = await get_user_role(current_user_id)
    return {"user_id": current_user_id, "role": role}


@app.put("/auth/change-password", response_model=Dict[str, Any])
async def change_password(data: ChangePasswordRequest):
    """Change password - requires old password verification"""
    try:
        is_valid, user_id = await verify_user_by_email(data.email, data.old_password)
        if not is_valid or not user_id:
            raise HTTPException(status_code=401, detail="Invalid email or password")

        config = ConfigManager()
        mysql_client = AsyncMySQL()
        try:
            await mysql_client.initialize(config.get('database'))
            salt = os.urandom(32).hex()
            new_hash = hash_password(data.new_password, salt)
            sql = config.get('sql.auth_update_password')
            await mysql_client.execute(sql, (new_hash, salt, user_id))
            return {"message": "Password changed successfully"}
        finally:
            await mysql_client.close()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Change password error: {e}")
        raise HTTPException(status_code=500, detail="Failed to change password")


@app.get("/auth/user-token", response_model=Dict[str, Any])
async def get_user_token(current_user_id: str = Depends(get_current_user)):
    """Get user's MCP token (from user_tokens table)"""
    config = ConfigManager()
    mysql_client = await get_auth_mysql_client()
    try:
        check_token_sql = config.get('sql.check_token')
        result = await mysql_client.execute_query(check_token_sql, (current_user_id,))

        if not result or len(result) == 0:
            # Create a new token if none exists
            import uuid
            from datetime import timedelta
            token_value = str(uuid.uuid4())
            expires_at = datetime.now() + timedelta(days=30)
            insert_token_sql = config.get('sql.insert_token')
            await mysql_client.execute(insert_token_sql, (current_user_id, token_value, expires_at))
            return {
                "user_id": current_user_id,
                "token": token_value,
                "expires_at": expires_at.isoformat()
            }

        return {
            "user_id": current_user_id,
            "token": result[0].get('token_value'),
            "expires_at": result[0].get('expires_at').isoformat() if result[0].get('expires_at') else None
        }
    finally:
        await mysql_client.close()

@app.get("/user-tools/{user_id}", response_model=List[Dict[str, Any]])
async def get_user_tools(user_id: str, current_user_id: str = Depends(get_current_user)):
    """
    Get tool list for the specified user
    """
    ensure_user_match(current_user_id, user_id)
    try:
        logger.info(f"Fetching tools for user: {user_id}")
        tools = await user_tool(user_id)
        return tools
    except Exception as e:
        logger.error(f"Error fetching user tools for {user_id}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@app.get("/system-tools", response_model=List[Dict[str, Any]])
async def get_system_tools_endpoint(current_user_id: str = Depends(get_current_user)):
    """
    Get system tools list (requires authentication)
    """
    try:
        logger.info(f"Fetching system tools for user: {current_user_id}")
        tools = await get_system_tools()
        return tools
    except Exception as e:
        logger.error(f"Error fetching system tools: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@app.get("/health")
async def health_check(current_user_id: str = Depends(get_current_user)):
    """
    Health check endpoint (requires authentication)
    """
    return {
        "status": "ok",
        "user_id": current_user_id
    }

async def check_or_create_user(user_id: str):
    """Check if user exists, create if not"""
    import uuid
    config = ConfigManager()
    mysql_client = AsyncMySQL()
    try:
        await mysql_client.initialize(config.get('database'))
        
        # Check if user exists
        check_user_sql = config.get('sql.check_user')
        user = await mysql_client.execute_query(check_user_sql, (user_id,))
        
        if not user:
            # Create new user
            create_user_sql = config.get('sql.create_user')
            salt = str(uuid.uuid4())
            await mysql_client.execute(create_user_sql, (user_id, salt, 'user'))
            logger.info(f"Created new user: {user_id} with salt: {salt}")
            
        return True
    except Exception as e:
        logger.error(f"Error checking/creating user {user_id}: {e}")
        return False
    finally:
        await mysql_client.close()

async def subscribe_tool_to_user(user_id: str, tool_data: Dict[str, Any]):
    """Subscribe a tool to a user"""
    import uuid
    from datetime import datetime, timedelta
    
    config = ConfigManager()
    mysql_client = AsyncMySQL()
    try:
        await mysql_client.initialize(config.get('database'))
        
        # Check/create user
        if not await check_or_create_user(user_id):
            raise ValueError(f"Failed to check/create user {user_id}")
            
        # Generate token and expiration
        token_value = str(uuid.uuid4())
        expires_at = datetime.now() + timedelta(days=30)
        
        # Check if user token already exists
        check_token_sql = config.get('sql.check_token')
        existing_token = await mysql_client.execute_query(check_token_sql, (user_id,))
        
        # Insert new token if none exists
        if not existing_token:
            insert_token_sql = config.get('sql.insert_token')
            await mysql_client.execute(insert_token_sql, (user_id, token_value, expires_at))
            logger.info(f"Inserted new token for user: {user_id}")
        else:
            logger.info(f"Token already exists for user: {user_id}, skipping insertion")
        
        # Get system tool info
        system_tools = await get_system_tools()
        tool_info = next((t for t in system_tools if t['tool_code'] == tool_data['tool_code']), None)
        
        if not tool_info:
            raise ValueError(f"Tool with code {tool_data['tool_code']} not found")
            
        # Insert user tool record
        subscribe_sql = config.get('sql.subscribe_tool')
        result = await mysql_client.execute(
            subscribe_sql,
            (
                user_id,
                tool_info['tool_code'],
                tool_data.get('tool_name', tool_info['tool_name']),
                tool_data.get('description', tool_info.get('description', '')),
                json.dumps(tool_data.get('user_params', {})),
                tool_data.get('is_active', True),
                json.dumps(tool_data.get('tool_params', {}))
            )
        )
        
        return result > 0
    except Exception as e:
        logger.error(f"Error subscribing tool {tool_data['tool_name']} to user {user_id}: {e}")
        return False
    finally:
        await mysql_client.close()

@app.post("/subscribe-tool", response_model=Dict[str, Any])
async def subscribe_tool_endpoint(tool_data: Dict[str, Any], current_user_id: str = Depends(get_current_user)):
    """Subscribe tool endpoint"""
    try:
        user_id = tool_data.get('user_id')
        if not user_id:
            raise HTTPException(status_code=400, detail="Missing user_id")
        ensure_user_match(current_user_id, user_id)
            
        # Check/create user
        if not await check_or_create_user(user_id):
            raise HTTPException(status_code=500, detail="Failed to check/create user")
            
        # Subscribe to tool
        if not await subscribe_tool_to_user(user_id, tool_data):
            raise HTTPException(status_code=500, detail="Failed to subscribe tool")
            
        return {
            "success": True,
            "message": "Tool subscribed successfully",
            "user_id": user_id,
            "tool_code": tool_data['tool_code']
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in subscribe tool: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/user-tools/{user_id}/{tool_id}", response_model=dict)
async def update_user_tool_endpoint(
    user_id: str,
    tool_id: int,
    tool_data: Dict[str, Any],
    current_user_id: str = Depends(get_current_user),
):
    """Update a specific tool for a user.
    Verifies user-tool ownership via the user_tool module."""
    ensure_user_match(current_user_id, user_id)
    try:
        logger.info(f"Updating tool {tool_id} for user: {user_id}, tool_data:{tool_data}")
        
        # Use user_tool module validation
        if not await verify_user_tool_access(user_id, tool_id):
            logger.warning(f"Access denied for user {user_id} to tool {tool_id}")
            raise HTTPException(
                status_code=404, 
                detail="Tool not found or does not belong to this user"
            )
            
        # Call update function from user_tool module
        updated_rows = await update_user_tool(user_id, tool_id, tool_data)
        
        # updated_rows == 0 means data unchanged (MySQL returns 0 for identical updates)
        logger.info(f"Successfully updated tool {tool_id} for user {user_id}, rows affected: {updated_rows}")
        return {
            "message": "Tool updated successfully" if updated_rows > 0 else "Tool data unchanged",
            "tool_id": tool_id,
            "user_id": user_id,
            "updated_rows": updated_rows
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating tool {tool_id} for user {user_id}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@app.post("/test-tool-code", response_model=Dict[str, Any])
async def test_tool_code_endpoint(
    data: Dict[str, Any],
    current_user_id: str = Depends(get_current_user),
):
    """Test whether tool code compiles successfully"""
    from tool_parser import compile_tool_function, extract_function_name
    code = data.get("code", "")
    config = data.get("user_parameters", {})
    parameters = data.get("param_description", {})

    if isinstance(config, str):
        config = json.loads(config)
    if isinstance(parameters, str):
        parameters = json.loads(parameters)

    if not code.strip():
        return {"success": False, "message": "Code cannot be empty"}

    func_name = extract_function_name(code)
    if not func_name:
        return {"success": False, "message": "No function definition found, ensure the code contains an async def function"}

    func = compile_tool_function(code, config=config, parameters=parameters)
    if func:
        return {"success": True, "message": f"Compiled successfully, function: {func_name}"}
    else:
        return {"success": False, "message": f"Compilation failed, please check code syntax"}


@app.post("/create-tool", response_model=Dict[str, Any])
async def create_tool_endpoint(tool_data: Dict[str, Any], current_user_id: str = Depends(get_current_user)):
    """
    Create a user-defined tool
    """
    owner = tool_data.get("owner", current_user_id)
    ensure_user_match(current_user_id, owner)
    tool_data["owner"] = owner
    try:
        logger.info(f"Creating new tool with data: {tool_data}")
        
        # Call create function from create_tool_manager
        affected_rows = await create_user_tool(tool_data)
        
        if affected_rows == 0:
            logger.error("Failed to create tool, no rows affected")
            raise HTTPException(
                status_code=500,
                detail="Failed to create tool"
            )
            
        logger.info("Tool created successfully")
        return {
            "message": "Tool created successfully",
            "tool_name": tool_data.get('tool_name'),
            "tool_code": tool_data.get('tool_code'),
            "affected_rows": affected_rows
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error creating tool: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/update-created-tool/{tool_code}", response_model=Dict[str, Any])
async def update_created_tool_endpoint(
    tool_code: str,
    tool_data: Dict[str, Any],
    current_user_id: str = Depends(get_current_user),
):
    """Update a user-created tool"""
    owner = tool_data.get("owner", current_user_id)
    ensure_user_match(current_user_id, owner)
    try:
        logger.info(f"Updating created tool {tool_code} for user: {owner}, data: {tool_data}")
        from models.models import ToolUpdate
        # Parse JSON string fields
        for field in ('user_parameters', 'param_description'):
            if field in tool_data and isinstance(tool_data[field], str):
                tool_data[field] = json.loads(tool_data[field])
        # Remove fields not in ToolUpdate
        update_fields = {k: v for k, v in tool_data.items()
                         if k in ToolUpdate.model_fields}
        tool_update = ToolUpdate(**update_fields)
        success = await create_tool_manager.update_user_tool(tool_code, tool_update, owner)
        if success:
            logger.info(f"Tool {tool_code} updated successfully")
            return {"message": "Tool updated successfully", "tool_code": tool_code}
        else:
            return {"message": "Data unchanged", "tool_code": tool_code}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating created tool {tool_code}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/user-created-tools/{user_id}", response_model=List[Dict[str, Any]])
async def get_user_created_tools_endpoint(user_id: str, current_user_id: str = Depends(get_current_user)):
    """
    Get all tools created by a user
    """
    ensure_user_match(current_user_id, user_id)
    try:
        logger.info(f"Fetching created tools for user: {user_id}")
        tools = await get_user_created_tools(user_id)
        return tools
    except Exception as e:
        logger.error(f"Error fetching created tools for user {user_id}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@app.get("/user-created-tool/{user_id}/{tool_code}", response_model=Dict[str, Any])
async def get_user_created_tool_endpoint(
    user_id: str,
    tool_code: str,
    current_user_id: str = Depends(get_current_user),
):
    """
    Get details of a specific user-created tool
    """
    ensure_user_match(current_user_id, user_id)
    try:
        logger.info(f"Fetching tool {tool_code} for user: {user_id}")
        tool = await get_user_created_tool(user_id, tool_code)
        
        if not tool:
            raise HTTPException(
                status_code=404,
                detail="Tool not found"
            )

        return tool
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching tool {tool_code} for user {user_id}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@app.post("/share-tool", response_model=Dict[str, Any])
async def share_tool_endpoint(
    share_data: Dict[str, Any],
    current_user_id: str = Depends(get_current_user),
):
    """Share a tool with other users (by email), creating is_active=0 user_tool records for them"""
    tool_code = share_data.get("tool_code")
    emails = share_data.get("emails", [])
    if not tool_code or not emails:
        raise HTTPException(status_code=400, detail="tool_code and emails are required")

    config = ConfigManager()
    mysql_client = AsyncMySQL()
    try:
        await mysql_client.initialize(config.get('database'))

        # Verify tool exists and belongs to current user
        rows = await mysql_client.execute_query(
            "SELECT tool_name, description, user_parameters, param_description FROM tools WHERE tool_code = %s AND owner = %s",
            (tool_code, current_user_id),
        )
        if not rows:
            raise HTTPException(status_code=404, detail="Tool not found or no permission to share")
        tool_info = rows[0]

        success_list = []
        fail_list = []

        for email in emails:
            email = email.strip()
            if not email:
                continue
            # Look up user_id by email
            user_rows = await mysql_client.execute_query(
                "SELECT user_id FROM users WHERE email = %s",
                (email,),
            )
            if not user_rows:
                fail_list.append(f"{email}(user not found)")
                continue

            target_user_id = user_rows[0]['user_id']
            try:
                subscribe_sql = config.get('sql.subscribe_tool')
                result = await mysql_client.execute(
                    subscribe_sql,
                    (
                        target_user_id,
                        tool_code,
                        tool_info.get('tool_name', ''),
                        tool_info.get('description', ''),
                        json.dumps({}),
                        0,
                        json.dumps(tool_info.get('param_description') or {}),
                    ),
                )
                if result > 0:
                    success_list.append(email)
                else:
                    fail_list.append(f"{email}(insert failed)")
            except Exception as e:
                if 'Duplicate' in str(e):
                    fail_list.append(f"{email}(already shared)")
                else:
                    fail_list.append(f"{email}({str(e)})")

        msg_parts = []
        if success_list:
            msg_parts.append(f"Shared to: {', '.join(success_list)}")
        if fail_list:
            msg_parts.append(f"Failed: {', '.join(fail_list)}")

        logger.info(f"Share tool {tool_code}: success={success_list}, fail={fail_list}")
        return {"message": '; '.join(msg_parts) or "No valid emails", "tool_code": tool_code}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error sharing tool {tool_code}: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        await mysql_client.close()


@app.put("/promote-tool/{tool_code}", response_model=Dict[str, Any])
async def promote_tool_endpoint(
    tool_code: str,
    current_user_id: str = Depends(get_current_user),
):
    """Promote a user tool to system tool (tool_type=system, is_public=1)"""
    config = ConfigManager()
    mysql_client = AsyncMySQL()
    try:
        await mysql_client.initialize(config.get('database'))

        # Verify tool exists and belongs to current user
        rows = await mysql_client.execute_query(
            "SELECT id FROM tools WHERE tool_code = %s AND owner = %s",
            (tool_code, current_user_id),
        )
        if not rows:
            raise HTTPException(status_code=404, detail="Tool not found or no permission")

        affected = await mysql_client.execute(
            "UPDATE tools SET tool_type = 'system', is_public = 1, updated_at = NOW() WHERE tool_code = %s",
            (tool_code,),
        )

        logger.info(f"Tool {tool_code} promoted to system by {current_user_id}, affected={affected}")
        return {"message": "Tool promoted to system tool", "tool_code": tool_code}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error promoting tool {tool_code}: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        await mysql_client.close()


# ==================== Admin Endpoints ====================

@app.get("/admin/users", response_model=List[Dict[str, Any]])
async def admin_list_users(current_user_id: str = Depends(require_admin)):
    """Admin: get all users list"""
    config = ConfigManager()
    mysql_client = AsyncMySQL()
    try:
        await mysql_client.initialize(config.get('database'))
        sql = config.get('sql.admin_list_users')
        users = await mysql_client.execute_query(sql, ())
        result = []
        for u in (users or []):
            result.append({
                "user_id": u.get("user_id"),
                "email": u.get("email", ""),
                "role": u.get("role", "user"),
                "is_active": u.get("is_active", 1),
                "created_at": u["created_at"].isoformat() if u.get("created_at") else None,
            })
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error listing users: {e}")
        raise HTTPException(status_code=500, detail="Failed to list users")
    finally:
        await mysql_client.close()


@app.put("/admin/users/{user_id}/role", response_model=Dict[str, Any])
async def admin_update_user_role(
    user_id: str,
    data: Dict[str, Any],
    current_user_id: str = Depends(require_admin),
):
    """Admin: change user role"""
    new_role = data.get("role")
    if new_role not in ("admin", "user", "guest"):
        raise HTTPException(status_code=400, detail="Invalid role. Must be admin, user, or guest")

    # Prevent admin from demoting themselves
    if user_id == current_user_id:
        raise HTTPException(status_code=400, detail="Cannot change your own role")

    config = ConfigManager()
    mysql_client = AsyncMySQL()
    try:
        await mysql_client.initialize(config.get('database'))
        sql = config.get('sql.admin_update_user_role')
        affected = await mysql_client.execute(sql, (new_role, user_id))
        if affected == 0:
            raise HTTPException(status_code=404, detail="User not found")
        return {"message": "Role updated", "user_id": user_id, "role": new_role}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating user role: {e}")
        raise HTTPException(status_code=500, detail="Failed to update role")
    finally:
        await mysql_client.close()


@app.delete("/admin/users/{user_id}", response_model=Dict[str, Any])
async def admin_delete_user(
    user_id: str,
    current_user_id: str = Depends(require_admin),
):
    """Admin: delete user and associated data"""
    if user_id == current_user_id:
        raise HTTPException(status_code=400, detail="Cannot delete yourself")

    config = ConfigManager()
    mysql_client = AsyncMySQL()
    try:
        await mysql_client.initialize(config.get('database'))
        # Delete associated data in order: subscriptions -> tokens -> user record
        await mysql_client.execute(config.get('sql.admin_delete_user'), (user_id,))
        await mysql_client.execute(config.get('sql.admin_delete_user_tokens'), (user_id,))
        affected = await mysql_client.execute(config.get('sql.admin_delete_user_record'), (user_id,))
        if affected == 0:
            raise HTTPException(status_code=404, detail="User not found")
        return {"message": "User deleted", "user_id": user_id}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting user: {e}")
        raise HTTPException(status_code=500, detail="Failed to delete user")
    finally:
        await mysql_client.close()


@app.put("/admin/users/{user_id}/reset-password", response_model=Dict[str, Any])
async def admin_reset_password(
    user_id: str,
    current_user_id: str = Depends(require_admin),
):
    """Admin: reset user password to default (123456)"""
    config = ConfigManager()
    mysql_client = AsyncMySQL()
    try:
        await mysql_client.initialize(config.get('database'))
        salt = os.urandom(32).hex()
        new_hash = hash_password("123456", salt)
        sql = config.get('sql.auth_update_password')
        affected = await mysql_client.execute(sql, (new_hash, salt, user_id))
        if affected == 0:
            raise HTTPException(status_code=404, detail="User not found")
        return {"message": "Password reset to default", "user_id": user_id}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error resetting password: {e}")
        raise HTTPException(status_code=500, detail="Failed to reset password")
    finally:
        await mysql_client.close()


@app.get("/admin/system-tool/{tool_code}", response_model=Dict[str, Any])
async def admin_get_system_tool(
    tool_code: str,
    current_user_id: str = Depends(require_admin),
):
    """Admin: get system tool details (for editing)"""
    config = ConfigManager()
    mysql_client = AsyncMySQL()
    try:
        await mysql_client.initialize(config.get('database'))
        sql = config.get('sql.admin_get_system_tool')
        rows = await mysql_client.execute_query(sql, (tool_code,))
        if not rows:
            raise HTTPException(status_code=404, detail="System tool not found")
        tool = rows[0]
        # Parse JSON fields
        for field in ('user_parameters', 'param_description'):
            if field in tool and isinstance(tool[field], str):
                try:
                    tool[field] = json.loads(tool[field])
                except (json.JSONDecodeError, TypeError):
                    tool[field] = {}
        return tool
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching system tool {tool_code}: {e}")
        raise HTTPException(status_code=500, detail="Failed to get system tool")
    finally:
        await mysql_client.close()


@app.put("/admin/system-tool/{tool_code}", response_model=Dict[str, Any])
async def admin_update_system_tool(
    tool_code: str,
    tool_data: Dict[str, Any],
    current_user_id: str = Depends(require_admin),
):
    """Admin: edit system tool"""
    config = ConfigManager()
    mysql_client = AsyncMySQL()
    try:
        await mysql_client.initialize(config.get('database'))
        # Parse JSON fields
        for field in ('user_parameters', 'param_description'):
            if field in tool_data and isinstance(tool_data[field], str):
                tool_data[field] = json.loads(tool_data[field])

        sql = config.get('sql.admin_update_system_tool')
        affected = await mysql_client.execute(
            sql,
            (
                tool_data.get('tool_name', ''),
                tool_data.get('category', ''),
                tool_data.get('description', ''),
                json.dumps(tool_data.get('user_parameters', {}), ensure_ascii=False),
                1 if tool_data.get('allow_custom_params') else 0,
                json.dumps(tool_data.get('param_description', {}), ensure_ascii=False),
                tool_data.get('code', ''),
                tool_code,
            ),
        )
        return {"message": "System tool updated", "tool_code": tool_code, "affected": affected}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating system tool {tool_code}: {e}")
        raise HTTPException(status_code=500, detail="Failed to update system tool")
    finally:
        await mysql_client.close()


@app.delete("/admin/system-tool/{tool_code}", response_model=Dict[str, Any])
async def admin_delete_system_tool(
    tool_code: str,
    current_user_id: str = Depends(require_admin),
):
    """Admin: delete system tool"""
    config = ConfigManager()
    mysql_client = AsyncMySQL()
    try:
        await mysql_client.initialize(config.get('database'))
        sql = config.get('sql.admin_delete_system_tool')
        affected = await mysql_client.execute(sql, (tool_code,))
        if affected == 0:
            raise HTTPException(status_code=404, detail="System tool not found")
        return {"message": "System tool deleted", "tool_code": tool_code}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting system tool {tool_code}: {e}")
        raise HTTPException(status_code=500, detail="Failed to delete system tool")
    finally:
        await mysql_client.close()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8002)
