#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""User tool test script with timeout and detailed logging"""

import asyncio
import logging
import sys
from datetime import datetime

# Fix Windows console encoding issue
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

# Configure detailed logging
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger(__name__)


async def test_database_connection():
    """Test database connection"""
    from async_mysql import create_mysql_client
    
    client = None
    try:
        # Set 30s timeout
        async with asyncio.timeout(30):
            client = create_mysql_client()
            
            await client.initialize()
            
            # Test ping
            is_alive = await client.ping()
            
            # Test query
            result = await client.execute_query("SELECT VERSION() as version, NOW() as server_time")
            
            return True
            
    except asyncio.TimeoutError:
        return False
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return False
        
    finally:
        if client:
            await client.close()


async def test_user_tool_query():
    """Test user tool query"""
    from user_tool import user_tool_manager
    
    try:
        # Set 60s timeout
        async with asyncio.timeout(60):
            test_user_id = "user2"
            
            result = await user_tool_manager.get_user_tools(test_user_id)
            
            if result:
                for i, tool in enumerate(result, 1):
                    pass
                
            return True
            
    except asyncio.TimeoutError:
        return False
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return False


async def main():
    """Main test function"""
    
    # Step 1: Test database connection
    db_ok = await test_database_connection()
    
    if not db_ok:
        return
    
    # Step 2: Test user tool query
    await test_user_tool_query()
    
    # Cleanup
    from user_tool import user_tool_manager
    await user_tool_manager.close()
    from async_mysql import AsyncMySQL
    await AsyncMySQL.shutdown()


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except Exception as e:
        import traceback
        traceback.print_exc()
