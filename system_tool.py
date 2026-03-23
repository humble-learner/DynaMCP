from async_mysql import AsyncMySQL
from connection_config import ConfigManager
import logging

logger = logging.getLogger(__name__)

async def get_system_tools():
    """
    Fetch the list of system tools
    SQL: select tool_name,category ,description  from tools t where tool_type  = 'system'
    """
    system_tools = []
    config = ConfigManager()
    connect_mysql = AsyncMySQL()
    
    # Define SQL query for system tools
    system_tools_sql = config.get('sql.system_tools_sql')
    
    try:
        await connect_mysql.initialize(config.get('database'))
        res = await connect_mysql.execute_query(system_tools_sql)
        
        for row in res:
            system_tools.append({
                "tool_name": row.get('tool_name'),
                "category": row.get('category'),
                "tool_code":row.get('tool_code'),
                "user_parameters": row.get('user_parameters',{}),
                "allow_custom_params":row.get('allow_custom_params',0),
                "param_description": row.get('param_description',{}),
                "description": row.get('description')
            })
            
        return system_tools
    except Exception as e:
        logger.error(f"Error fetching system tools: {e}")
        return []
    finally:
        await connect_mysql.close()



