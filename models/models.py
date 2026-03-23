"""Data model definitions.
Pydantic model classes based on the SQL schema.
"""

import json
from datetime import datetime
from typing import Optional, Literal
from enum import Enum
from pydantic import BaseModel, Field, field_validator, ConfigDict


class ToolType(str, Enum):
    """Tool type enum"""
    SYSTEM = "system"
    GROUP = "group"
    USER = "user"
    PRODUCT = "product"


class UserRole(str, Enum):
    """User role enum"""
    ADMIN = "admin"
    USER = "user"
    GUEST = "guest"


class TokenType(str, Enum):
    """Token type enum"""
    ACCESS = "access"
    REFRESH = "refresh"


class ToolBase(BaseModel):
    """Tool base model"""
    tool_name: Optional[str] = Field(None, description="Tool name")
    tool_code: Optional[str] = Field(None, description="Unique tool code")
    tool_type: Optional[ToolType] = Field(None, description="Tool type")
    category: Optional[str] = Field(None, description="Tool category")
    description: Optional[str] = Field(None, description="Tool description")
    user_parameters: Optional[dict] = Field(None, description="Parameter JSON Schema")
    allow_custom_params: Optional[int] = Field(None, description="Allow custom parameters")
    param_description: Optional[dict] = Field(None, description="Parameter description JSON")
    code: Optional[str] = Field(None, description="Code template")
    owner: Optional[str] = Field(None, description="Owner/creator")
    is_active: Optional[int] = Field(None, description="Is active")
    is_public: Optional[int] = Field(None, description="Is public")

    @field_validator('user_parameters', 'param_description', mode='before')
    @classmethod
    def parse_json_string(cls, v):
        if isinstance(v, str):
            return json.loads(v)
        return v


class ToolCreate(ToolBase):
    """Tool creation model"""
    pass


class ToolUpdate(BaseModel):
    """Tool update model"""
    tool_name: Optional[str] = None
    tool_type: Optional[ToolType] = None
    category: Optional[str] = None
    description: Optional[str] = None
    user_parameters: Optional[dict] = None
    allow_custom_params: Optional[int] = None
    param_description: Optional[dict] = None
    code: Optional[str] = None
    owner: Optional[str] = None
    is_active: Optional[int] = None
    is_public: Optional[int] = None


class Tool(ToolBase):
    """Complete tool model"""
    id: Optional[int] = Field(None, description="Primary key ID")
    created_at: Optional[datetime] = Field(None, description="Created at")
    updated_at: Optional[datetime] = Field(None, description="Updated at")
    
    model_config = ConfigDict(
        from_attributes=True,  # Allow creation from ORM objects
        json_encoders={
            datetime: lambda v: v.isoformat()
        }
    )


class UserBase(BaseModel):
    """User base model"""
    user_id: str = Field(..., description="Unique user identifier")
    salt: str = Field(..., description="Password salt")
    password_hash: str = Field(..., description="Hashed password")
    role: UserRole = Field(default=UserRole.USER, description="User role")
    is_active: int = Field(default=1, description="Is active")


class UserCreate(UserBase):
    """User creation model"""
    pass


class UserUpdate(BaseModel):
    """User update model"""
    salt: Optional[str] = None
    password_hash: Optional[str] = None
    role: Optional[UserRole] = None
    is_active: Optional[int] = None


class User(UserBase):
    """Complete user model"""
    id: Optional[int] = Field(None, description="Primary key ID")
    created_at: Optional[datetime] = Field(None, description="Created at")
    updated_at: Optional[datetime] = Field(None, description="Updated at")
    
    model_config = ConfigDict(
        from_attributes=True,
        json_encoders={
            datetime: lambda v: v.isoformat()
        }
    )
    
    def check_password(self, password: str, hash_func) -> bool:
        """Verify password.

        Args:
            password: User-provided password
            hash_func: Password hash function with signature (password: str, salt: str) -> str

        Returns:
            bool: Whether the password matches
        """
        computed_hash = hash_func(password, self.salt)
        return computed_hash == self.password_hash


class UserTokenBase(BaseModel):
    """User token base model"""
    user_id: str = Field(..., description="Associated user ID")
    token_value: str = Field(..., description="Token value")
    token_type: TokenType = Field(default=TokenType.ACCESS, description="Token type")
    is_revoked: int = Field(default=0, description="Is revoked")
    expires_at: datetime = Field(..., description="Expires at")


class UserTokenCreate(UserTokenBase):
    """Token creation model"""
    pass


class UserTokenUpdate(BaseModel):
    """Token update model"""
    is_revoked: Optional[int] = None
    expires_at: Optional[datetime] = None


class UserToken(UserTokenBase):
    """Complete user token model"""
    id: Optional[int] = Field(None, description="Primary key ID")
    created_at: Optional[datetime] = Field(None, description="Created at")
    updated_at: Optional[datetime] = Field(None, description="Updated at")
    
    model_config = ConfigDict(
        from_attributes=True,
        json_encoders={
            datetime: lambda v: v.isoformat()
        }
    )
    
    def is_expired(self) -> bool:
        """Check if the token has expired"""
        return datetime.now() > self.expires_at
    
    def is_valid(self) -> bool:
        """Check if the token is valid (not expired and not revoked)"""
        return not self.is_revoked and not self.is_expired()
    
    def revoke(self):
        """Revoke the token"""
        self.is_revoked = 1


class UserToolBase(BaseModel):
    """User tool instance base model"""
    user_id: str = Field(..., description="Unique user identifier")
    tool_code: str = Field(..., description="Tool code")
    instance_name: str = Field(..., description="Instance name")
    instance_description: Optional[str] = Field(None, description="Instance description")
    instance_config: dict = Field(..., description="Instance config parameters")
    instance_param_description: Optional[dict] = Field(None, description="Custom parameter description")
    is_active: int = Field(default=1, description="Is active")


class UserToolCreate(UserToolBase):
    """User tool instance creation model"""
    pass


class UserToolUpdate(BaseModel):
    """User tool instance update model"""
    instance_description: Optional[str] = None
    instance_config: Optional[dict] = None
    instance_param_description: Optional[dict] = None
    is_active: Optional[int] = None


class UserTool(UserToolBase):
    """Complete user tool instance model"""
    id: Optional[int] = Field(None, description="Primary key ID")
    created_at: Optional[datetime] = Field(None, description="Created at")
    updated_at: Optional[datetime] = Field(None, description="Updated at")
    
    model_config = ConfigDict(
        from_attributes=True,
        json_encoders={
            datetime: lambda v: v.isoformat()
        }
    )
    
    def get_unique_key(self) -> str:
        """Get unique identifier key"""
        return f"{self.user_id}:{self.tool_code}:{self.instance_name}"


# Table name constants
class TableNames:
    """Database table name constants"""
    TOOLS = "tools"
    USERS = "users"
    USER_TOKENS = "user_tokens"
    USER_TOOL = "user_tool"


# Field name constants
class ToolFields:
    """Tools table field name constants"""
    ID = "id"
    TOOL_NAME = "tool_name"
    TOOL_CODE = "tool_code"
    TOOL_TYPE = "tool_type"
    CATEGORY = "category"
    DESCRIPTION = "description"
    USER_PARAMETERS = "user_parameters"
    ALLOW_CUSTOM_PARAMS = "allow_custom_params"
    PARAM_DESCRIPTION = "param_description"
    CODE = "code"
    OWNER = "owner"
    IS_ACTIVE = "is_active"
    IS_PUBLIC = "is_public"
    CREATED_AT = "created_at"
    UPDATED_AT = "updated_at"


class UserFields:
    """Users table field name constants"""
    ID = "id"
    USER_ID = "user_id"
    SALT = "salt"
    PASSWORD_HASH = "password_hash"
    ROLE = "role"
    IS_ACTIVE = "is_active"
    CREATED_AT = "created_at"
    UPDATED_AT = "updated_at"


class UserTokenFields:
    """User tokens table field name constants"""
    ID = "id"
    USER_ID = "user_id"
    TOKEN_VALUE = "token_value"
    TOKEN_TYPE = "token_type"
    IS_REVOKED = "is_revoked"
    EXPIRES_AT = "expires_at"
    CREATED_AT = "created_at"
    UPDATED_AT = "updated_at"


class UserToolFields:
    """User tool table field name constants"""
    ID = "id"
    USER_ID = "user_id"
    TOOL_CODE = "tool_code"
    INSTANCE_NAME = "instance_name"
    INSTANCE_DESCRIPTION = "instance_description"
    INSTANCE_CONFIG = "instance_config"
    INSTANCE_PARAM_DESCRIPTION = "instance_param_description"
    IS_ACTIVE = "is_active"
    CREATED_AT = "created_at"
    UPDATED_AT = "updated_at"
