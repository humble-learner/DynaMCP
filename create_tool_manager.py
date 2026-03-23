import uuid
import json
from datetime import datetime
from typing import List, Optional, Dict, Any

import asyncio
from async_mysql import AsyncMySQL
from connection_config import ConfigManager

from models.models import (
    Tool, ToolCreate, ToolUpdate, ToolType,
    ToolFields, TableNames
)

# Config manager instance
config = ConfigManager()


class CreateToolManager:
    """Tool creation manager for handling user-created tool operations"""
    
    def __init__(self):
        self.mysql_client = None
        self.initialized = False
    
    async def __aenter__(self):
        """Async context manager entry"""
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit, ensures proper resource cleanup"""
        await self.close()
        return False
    
    async def _ensure_initialized(self):
        """Ensure MySQL client is initialized"""
        if not self.initialized:
            if not self.mysql_client:
                self.mysql_client = AsyncMySQL()
            await self.mysql_client.initialize(config.get('database'))
            self.initialized = True
    
    def _dict_to_tool(self, data: Dict[str, Any]) -> Tool:
        """Convert a dictionary to a Tool object"""
        # Create a copy to avoid modifying original data
        processed_data = data.copy()
        
        # Field processor mapping
        processors = {
            ToolFields.USER_PARAMETERS: lambda v: json.loads(v) if isinstance(v, str) else v,
            ToolFields.PARAM_DESCRIPTION: lambda v: json.loads(v) if isinstance(v, str) else v,
            ToolFields.ALLOW_CUSTOM_PARAMS: lambda v: 1 if v is True else (0 if v is False else v),
            ToolFields.IS_ACTIVE: lambda v: 1 if v is True else (0 if v is False else v),
            ToolFields.IS_PUBLIC: lambda v: 1 if v is True else (0 if v is False else v),
        }
        
        # Apply processors
        for field, processor in processors.items():
            if field in processed_data:
                processed_data[field] = processor(processed_data[field])
        
        return Tool(**processed_data)
    
    def _tool_to_db_params(self, tool: ToolCreate) -> tuple:
        """Convert a ToolCreate object to a database parameter tuple"""
        # Field order mapping
        field_order = [
            ToolFields.TOOL_NAME,
            ToolFields.TOOL_CODE,
            ToolFields.TOOL_TYPE,
            ToolFields.CATEGORY,
            ToolFields.DESCRIPTION,
            ToolFields.USER_PARAMETERS,
            ToolFields.ALLOW_CUSTOM_PARAMS,
            ToolFields.PARAM_DESCRIPTION,
            ToolFields.CODE,
            ToolFields.OWNER,
            ToolFields.IS_ACTIVE,
            ToolFields.IS_PUBLIC,
            ToolFields.CREATED_AT,
            ToolFields.UPDATED_AT,
        ]
        
        # Field processors
        processors = {
            ToolFields.TOOL_TYPE: lambda v: v.value if isinstance(v, ToolType) else v,
            ToolFields.USER_PARAMETERS: lambda v: json.dumps(v) if v else None,
            ToolFields.ALLOW_CUSTOM_PARAMS: lambda v: 1 if v else 0,
            ToolFields.PARAM_DESCRIPTION: lambda v: json.dumps(v) if v else None,
            ToolFields.IS_ACTIVE: lambda v: 1 if v else 0,
            ToolFields.IS_PUBLIC: lambda v: 1 if v else 0,
            ToolFields.CREATED_AT: lambda v: v if v else datetime.now(),
            ToolFields.UPDATED_AT: lambda v: v if v else datetime.now(),
        }
        
        # Get model data and process
        tool_dict = tool.model_dump()
        params = []
        
        for field in field_order:
            value = tool_dict.get(field)
            if field in processors:
                value = processors[field](value)
            params.append(value)
        
        return tuple(params)
    
    async def create_user_tool(self, tool: ToolCreate) -> int:
        """Create a user-defined tool.

        Args:
            tool: ToolCreate object containing all tool fields

        Returns:
            Number of inserted rows
        """
        try:
            await self._ensure_initialized()
            
            # Convert to database parameters
            params = self._tool_to_db_params(tool)
            
            # Execute insert
            affected_rows = await self.mysql_client.execute(
                config.get('sql.user_create_tool'),
                params
            )

            return affected_rows
            
        except Exception as e:
            return 0
    
    async def create_user_tool_from_dict(self, tool_data: Dict[str, Any]) -> int:
        """Create a user-defined tool from a dict (backward compatible).

        Args:
            tool_data: Dictionary containing all tool fields

        Returns:
            Number of inserted rows
        """
        # Default value mapping
        defaults = {
            ToolFields.TOOL_CODE: lambda: str(uuid.uuid4()).replace('-', ''),
            ToolFields.TOOL_TYPE: ToolType.GROUP,
            ToolFields.OWNER: 'user',
            ToolFields.IS_ACTIVE: 1,
            ToolFields.IS_PUBLIC: 0,
            ToolFields.ALLOW_CUSTOM_PARAMS: 0,
        }
        
        # Apply defaults
        for field, default_value in defaults.items():
            if field not in tool_data or not tool_data[field]:
                tool_data[field] = default_value() if callable(default_value) else default_value
        
        # Create ToolCreate object
        tool = ToolCreate(**tool_data)
        return await self.create_user_tool(tool)
    
    async def get_user_created_tools(self, user_id: str) -> List[Tool]:
        """Get all tools created by a user.

        Args:
            user_id: User ID

        Returns:
            List of Tool objects
        """
        try:
            await self._ensure_initialized()
            rows = await self.mysql_client.execute_query(
                config.get('sql.user_created_tools'),
                (user_id,)
            )
            return [self._dict_to_tool(row) for row in rows]
        except Exception as e:
            return []
    
    async def get_user_created_tool(self, user_id: str, tool_code: str) -> Optional[Tool]:
        """Get a specific user-created tool.

        Args:
            user_id: User ID
            tool_code: Tool code

        Returns:
            Tool object or None
        """
        try:
            await self._ensure_initialized()
            rows = await self.mysql_client.execute_query(
                config.get('sql.user_created_tool'),
                (user_id, tool_code)
            )
            if rows:
                return self._dict_to_tool(rows[0])
            return None
        except Exception as e:
            return None
    
    def _build_update_sql(self, tool_update: ToolUpdate, table_name: str = TableNames.TOOLS) -> tuple[str, tuple]:
        """Build update SQL and parameters.

        Args:
            tool_update: ToolUpdate object
            table_name: Table name

        Returns:
            (SQL statement, parameter tuple)
        """
        # Get non-None fields
        update_dict = tool_update.model_dump(exclude_none=True)
        
        if not update_dict:
            return None, None
        
        # Field processor mapping
        field_processors = {
            ToolFields.TOOL_NAME: lambda v: v,
            ToolFields.TOOL_TYPE: lambda v: v.value if isinstance(v, ToolType) else v,
            ToolFields.CATEGORY: lambda v: v,
            ToolFields.DESCRIPTION: lambda v: v,
            ToolFields.USER_PARAMETERS: lambda v: json.dumps(v) if v else None,
            ToolFields.ALLOW_CUSTOM_PARAMS: lambda v: 1 if v else 0,
            ToolFields.PARAM_DESCRIPTION: lambda v: json.dumps(v) if v else None,
            ToolFields.CODE: lambda v: v,
            ToolFields.OWNER: lambda v: v,
            ToolFields.IS_ACTIVE: lambda v: 1 if v else 0,
            ToolFields.IS_PUBLIC: lambda v: 1 if v else 0,
        }
        
        # Build SET clause and parameters
        set_clauses = []
        params = []
        
        for field_name, field_value in update_dict.items():
            if field_name in field_processors:
                set_clauses.append(f"{field_name} = %s")
                params.append(field_processors[field_name](field_value))
        
        # Add update timestamp
        set_clauses.append(f"{ToolFields.UPDATED_AT} = %s")
        params.append(datetime.now())
        
        # Build complete SQL
        sql = f"UPDATE {table_name} SET {', '.join(set_clauses)}"
        
        return sql, tuple(params)
    
    async def update_user_tool(self, tool_code: str, tool_update: ToolUpdate, user_id: str) -> bool:
        """Update a user tool.

        Args:
            tool_code: Tool code
            tool_update: ToolUpdate object with fields to update
            user_id: User ID (for access verification)

        Returns:
            Whether the update was successful
        """
        try:
            await self._ensure_initialized()
            
            # Build SQL and parameters
            sql, params = self._build_update_sql(tool_update)
            
            if not sql:
                return False
            
            # Add WHERE condition parameters
            params = params + (user_id, tool_code)
            
            # Add WHERE clause
            sql += f" WHERE {ToolFields.OWNER} = %s AND {ToolFields.TOOL_CODE} = %s"
            
            affected_rows = await self.mysql_client.execute(sql, params)
            return affected_rows > 0
            
        except Exception as e:
            return False
    
    async def delete_user_tool(self, tool_code: str, user_id: str) -> bool:
        """Delete a user tool.

        Args:
            tool_code: Tool code
            user_id: User ID (for access verification)

        Returns:
            Whether the deletion was successful
        """
        try:
            await self._ensure_initialized()
            
            sql = f"""
                DELETE FROM {TableNames.TOOLS}
                WHERE {ToolFields.OWNER} = %s AND {ToolFields.TOOL_CODE} = %s
            """
            affected_rows = await self.mysql_client.execute(sql, (user_id, tool_code))
            return affected_rows > 0
            
        except Exception as e:
            return False
    
    async def close(self):
        """Close MySQL client connection"""
        if self.mysql_client:
            try:
                await self.mysql_client.close()
                # Close all pools to ensure cleanup before event loop closes
                from async_mysql import AsyncMySQL
                await AsyncMySQL.shutdown()
            except RuntimeError as e:
                # Ignore event loop closed errors
                if "Event loop is closed" not in str(e):
                    raise
            self.mysql_client = None
            self.initialized = False

# Create global manager instance
create_tool_manager = CreateToolManager()


# Maintain backward compatibility
async def create_user_tool(tool_data: Dict[str, Any]) -> int:
    """Create a user tool (backward compatible)"""
    return await create_tool_manager.create_user_tool_from_dict(tool_data)


async def get_user_created_tools(user_id: str) -> List[Dict]:
    """Get user-created tools list (backward compatible)"""
    tools = await create_tool_manager.get_user_created_tools(user_id)
    return [tool.model_dump() for tool in tools]


async def get_user_created_tool(user_id: str, tool_code: str) -> Optional[Dict]:
    """Get a specific user-created tool (backward compatible)"""
    tool = await create_tool_manager.get_user_created_tool(user_id, tool_code)
    return tool.model_dump() if tool else None

if __name__ == '__main__':
    async def main():
        # Use context manager to ensure proper resource cleanup
        async with CreateToolManager() as manager:
            # Test creating tool with model class
            new_tool = ToolCreate(
                tool_name='test_tool',
                tool_code='test_tool_model3',
                tool_type=ToolType.USER,
                category='utility',
                description='Test tool (using model class)',
                user_parameters={'param1': 'value1'},
                allow_custom_params=1,
                param_description={'param1': 'parameter 1'},
                code='print("Hello World")',
                owner='user1',
                is_active=1,
                is_public=0
            )
            result = await manager.create_user_tool(new_tool)
            
            # Test creating tool with dict (backward compatible)
            new_tool_dict = {
                'tool_name': 'test_tool_2',
                'tool_code': 'test_tool_dict3',
                'tool_type': 'user',
                'category': 'utility',
                'description': 'Test tool (using dict)',
                'user_parameters': {},
                'allow_custom_params': True,
                'param_description': {},
                'code': 'print("Hello World")',
                'owner': 'user1',
                'is_active': True,
                'is_public': False
            }
            result_dict = await manager.create_user_tool_from_dict(new_tool_dict)
            
            # Test getting tool list
            tools = await manager.get_user_created_tools('user1')
            
            # Test getting tool details
            tool_detail = await manager.get_user_created_tool('user1', 'test_tool_model')
            if tool_detail:
                pass
            
            # Test updating tool
            update_data = ToolUpdate(
                description='Updated description',
                is_active=0
            )
            update_result = await manager.update_user_tool('test_tool_model3', update_data, 'user1')
            
            # Test deleting tool
            delete_result = await manager.delete_user_tool('test_tool_dict3', 'user1')
    
    asyncio.run(main())
