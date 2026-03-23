from async_mysql import AsyncMySQL
import asyncio
from connection_config import ConfigManager
from typing import Dict, Any, List
import json
import logging
from tool_parser import compile_tool_function, UserTool

# Config manager instance
config = ConfigManager()
logger = logging.getLogger(__name__)

class UserToolManager:
    """User tool manager that avoids global instance issues"""
    
    def __init__(self):
        self.mysql_client = None
        self.initialized = False
    
    async def _ensure_initialized(self):
        """Ensure MySQL client is initialized"""
        if not self.initialized:
            if not self.mysql_client:
                self.mysql_client = AsyncMySQL()
            await self.mysql_client.initialize(config.get('database'))
            self.initialized = True
    
    async def get_user_tools(self, userid: str) -> List[Dict]:
        """Get tool list for the specified user"""
        try:
            await self._ensure_initialized()
            res = await self.mysql_client.execute_query(config.get('sql.user_tools'), (userid,))
            user_func = []
            for i in res:
                user_func.append({
                    "id": i.get('id'),
                    "category": i.get('category'),
                    "tool_name": i.get('instance_name'),
                    "config": i.get('instance_config'),
                    "func_desctiption": i.get('instance_description'),
                    "func_param": i.get('param_description'),
                    "is_enabled": i.get('is_active'),
                    "allow_custom_params":i.get('allow_custom_params'),
                    "protected_fields":i.get('protected_fields')
                })
                
            return user_func     
        except Exception as e:
            logger.error(f"Error fetching user tool list: {e}")
            return []
        # Note: do not close the pool; keep long connections for performance

    async def get_user_tools_for_mcp(self, userid: str) -> List[Dict]:
        """Get user tool list for MCP"""
        try:
            await self._ensure_initialized()
            res = await self.mysql_client.execute_query(config.get('sql.user_tools_for_mcp'), (userid,))
            user_func = []
            for i in res:
                user_tool_info = UserTool(**i)
                single_func = compile_tool_function(user_tool_info.code, user_tool_info.instance_config,
                                                    user_tool_info.param_description)
                if single_func:
                    user_func.append({"tool_name": i.get('instance_name'), "fun": single_func,
                                      "func_desctiption": user_tool_info.instance_description})

            return user_func
        except Exception as e:
            logger.error(f"Error fetching user tool list: {e}")
            return []
    async def verify_user_tool_access(self, user_id: str, tool_id: int) -> bool:
        """
        Verify whether the user has access to the specified tool
        """
        try:
            await self._ensure_initialized()
            
            result = await self.mysql_client.execute_query(config.get('sql.verify_user_tool_access'), (user_id, tool_id))
            
            return len(result) > 0
            
        except Exception as e:
            logger.error(f"Error verifying user tool access: {e}")
            return False
        # Note: do not close the pool; keep long connections for performance
    
    async def update_user_tool(self, user_id: str, tool_id: int, tool_data: Dict[str, Any]) -> int:
        """
        Update user tool info.
        Returns the number of affected rows.
        """
        try:
            await self._ensure_initialized()
            
            # Verify user access to the tool
            if not await self.verify_user_tool_access(user_id, tool_id):
                logger.warning(f"User {user_id} has no access to tool {tool_id}")
                return 0
                
            # Build update fields
            update_fields = []
            update_params = []
            
            # Build update statement from provided data
            if 'instance_name' in tool_data:
                update_fields.append("instance_name = %s")
                update_params.append(tool_data['instance_name'])
            
            if 'instance_config' in tool_data:
                update_fields.append("instance_config = %s")
                update_params.append(json.dumps(tool_data['instance_config']))

            if 'param_description' in tool_data:
                update_fields.append("instance_param_description = %s")
                update_params.append(json.dumps(tool_data['param_description']))

            if 'instance_description' in tool_data:
                update_fields.append("instance_description = %s")
                update_params.append(tool_data['instance_description'])

            
            if 'is_active' in tool_data:
                update_fields.append("is_active = %s")
                update_params.append(tool_data['is_active'])
            
            if not update_fields:
                return 0
                
            # Add common parameters
            update_params.extend([tool_id, user_id])
            
            # Execute update
            update_query = f"""
                UPDATE user_tool 
                SET {', '.join(update_fields)} 
                WHERE id = %s AND user_id =  %s
            """
            updated_rows = await self.mysql_client.execute(update_query, update_params)

            return updated_rows
            
        except Exception as e:
            logger.error(f"Error updating user tool: {e}")
            return 0
        # Note: do not close the pool; keep long connections for performance
    
    async def close(self):
        """Close MySQL client connection"""
        if self.mysql_client:
            await self.mysql_client.close()
            self.mysql_client = None
            self.initialized = False

# Create global manager instance
user_tool_manager = UserToolManager()

# Maintain backward compatibility
async def user_tool(userid: str) -> List[Dict]:
    """Get user tool list (backward compatible)"""
    return await user_tool_manager.get_user_tools(userid)

async def get_user_tools_for_mcp(userid: str) -> List[Dict]:

    return await user_tool_manager.get_user_tools_for_mcp(userid)

async def verify_user_tool_access(user_id: str, tool_id: int) -> bool:
    """
    Verify whether the user has access to the specified tool (backward compatible)
    """
    return await user_tool_manager.verify_user_tool_access(user_id, tool_id)

async def update_user_tool(user_id: str, tool_id: int, tool_data: Dict[str, Any]) -> int:
    """
    Update user tool info (backward compatible).
    Returns the number of affected rows.
    """
    return await user_tool_manager.update_user_tool(user_id, tool_id, tool_data)



if __name__ == '__main__':
    async def main():
        try:
            result = await user_tool(userid="user2")
        finally:
            # Close connections on exit
            await user_tool_manager.close()
            # Close all connection pools
            from async_mysql import AsyncMySQL
            await AsyncMySQL.shutdown()
    
    asyncio.run(main())
