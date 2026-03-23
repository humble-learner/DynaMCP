#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""High-performance async MySQL utility - improved version
Implemented with aiomysql, supports connection pool management and auto-reconnect"""

import asyncio
import logging
import time
from typing import Dict, List, Optional, Any
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
import aiomysql
from aiomysql import OperationalError, InterfaceError, Pool

# Import config management and model definitions
from connection_config import ConfigManager
from models.models import (
    TableNames,
    ToolFields
)

# Configure logging
logger = logging.getLogger(__name__)

@dataclass
class MySQLPoolConfig:
    """MySQL connection pool configuration"""
    host: str = "localhost"
    port: int = 3306
    user: str = ""
    password: str = ""
    database: str = ""
    ssl_mode: str = "disable"  # disable/basic/strict
    ssl_ca: Optional[str] = None
    ssl_cert: Optional[str] = None
    ssl_key: Optional[str] = None
    
    # Connection pool parameters
    minsize: int = 1
    maxsize: int = 10
    pool_recycle: int = 3600          # Connection recycle time (seconds)
    pool_timeout: int = 30            # Acquire connection timeout (seconds)
    connect_timeout: int = 10         # Connection timeout (seconds)
    
    def to_aiomysql_kwargs(self) -> Dict[str, Any]:
        """Convert to aiomysql.create_pool kwargs"""
        kwargs = {
            "host": self.host,
            "port": self.port,
            "user": self.user,
            "password": self.password,
            "db": self.database,
            "minsize": 1,  # Min connections fixed at 1 to ensure pool always has connections
            "maxsize": self.maxsize,
            "pool_recycle": self.pool_recycle,
            "connect_timeout": self.connect_timeout,
            "autocommit": True,
            "cursorclass": aiomysql.DictCursor,
        }
        
        if self.ssl_mode != "disable":
            import ssl
            ssl_context = None
            if self.ssl_mode == "basic":
                ssl_context = ssl.create_default_context()
                ssl_context.check_hostname = False
                ssl_context.verify_mode = ssl.CERT_NONE
            elif self.ssl_mode == "strict":
                if self.ssl_ca and self.ssl_cert and self.ssl_key:
                    ssl_context = ssl.create_default_context(
                        purpose=ssl.Purpose.SERVER_AUTH,
                        cafile=self.ssl_ca
                    )
                    ssl_context.load_cert_chain(
                        certfile=self.ssl_cert,
                        keyfile=self.ssl_key
                    )
                else:
                    logger.warning(
                        "SSL strict mode requires ssl_ca, ssl_cert and ssl_key; falling back to no SSL"
                    )
            
            if ssl_context:
                kwargs["ssl"] = ssl_context
                
        return kwargs


class ConnectionPoolManager:
    """Connection pool manager with on-demand creation and caching of multiple pools"""
    
    _instance = None
    _pools: Dict[str, Pool] = {}
    _lock = asyncio.Lock()
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    @classmethod
    async def get_pool(cls, config: MySQLPoolConfig) -> Pool:
        """Get a connection pool, creating one if it doesn't exist"""
        # Generate unique pool identifier
        pool_id = f"{config.host}:{config.port}/{config.database}"
        
        async with cls._lock:
            if pool_id in cls._pools:
                pool = cls._pools[pool_id]
                # Check if the pool is healthy
                if not pool.closed:
                    try:
                        async with pool.acquire() as conn:
                            await conn.ping()
                        return pool
                    except (OperationalError, InterfaceError):
                        logger.warning(f"Pool {pool_id} is unhealthy, recreating")
                        pool.close()
                        await pool.wait_closed()
                        del cls._pools[pool_id]
                else:
                    del cls._pools[pool_id]
            
            # Create a new connection pool
            logger.info(f"Creating MySQL connection pool: {pool_id}")
            pool_kwargs = config.to_aiomysql_kwargs()
            
            try:
                pool = await aiomysql.create_pool(**pool_kwargs)
                cls._pools[pool_id] = pool
                return pool
            except Exception as e:
                logger.error(f"Failed to create pool: {pool_id}, error: {e}")
                raise
    
    @classmethod
    async def close_all_pools(cls):
        """Close all connection pools"""
        async with cls._lock:
            for pool_id, pool in list(cls._pools.items()):
                if not pool.closed:
                    pool.close()
                    await pool.wait_closed()
                del cls._pools[pool_id]
            logger.info("All MySQL connection pools closed")
    
    @classmethod
    def get_pool_stats(cls) -> Dict[str, Any]:
        """Get connection pool statistics"""
        stats = {
            "total_pools": len(cls._pools),
            "pools": {}
        }
        
        for pool_id, pool in cls._pools.items():
            stats["pools"][pool_id] = {
                "size": pool.size,
                "free_size": pool.freesize,
                "closed": pool.closed
            }
        
        return stats


class AsyncMySQL:
    """High-performance async MySQL utility with auto-reconnect and pool management"""
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """Initialize MySQL client"""
        self.config = MySQLPoolConfig()
        if config:
            self._update_config(config)
        
        self.pool = None
        self.pool_manager = ConnectionPoolManager()
        self.max_retries = 3
        self.retry_delay = 1
        self.query_timeout = 30  # Query timeout
        self.health_check_interval = 30.0
        self._last_health_check = 0.0
    
    def _update_config(self, config: Dict[str, Any]):
        """Update configuration"""
        for key, value in config.items():
            if hasattr(self.config, key):
                setattr(self.config, key, value)
            
        # Backward-compatible config key names
        if "passwd" in config:
            self.config.password = config["passwd"]
        if "db" in config:
            self.config.database = config["db"]
        
    async def initialize(self, config: Optional[Dict[str, Any]] = None):
        """Initialize MySQL connection pool"""
        if config:
            self._update_config(config)
        
        if not self.pool:
            self.pool = await self.pool_manager.get_pool(self.config)
            self._last_health_check = time.monotonic()
        return self
    
    async def _ensure_connection(self):
        """Ensure connection is alive with pool-level health check"""
        if not self.pool or self.pool.closed:
            self.pool = await self.pool_manager.get_pool(self.config)
            self._last_health_check = time.monotonic()
            return

        now = time.monotonic()
        if now - self._last_health_check < self.health_check_interval:
            return
        
        try:
            async with self.pool.acquire() as conn:
                await conn.ping()
            self._last_health_check = now
        except (OperationalError, InterfaceError) as e:
            logger.warning(f"MySQL pool health check failed: {e}, rebuilding pool...")
            self.pool = await self.pool_manager.get_pool(self.config)
            self._last_health_check = time.monotonic()
    
    @asynccontextmanager
    async def get_connection(self):
        """Acquire a MySQL connection with auto-retry and timeout"""
        for attempt in range(self.max_retries):
            try:
                await self._ensure_connection()
                
                # Acquire connection with timeout
                try:
                    async with asyncio.timeout(self.query_timeout):
                        async with self.pool.acquire() as conn:
                            async with conn.cursor(aiomysql.DictCursor) as cursor:
                                yield conn, cursor
                    break
                except asyncio.TimeoutError:
                    if attempt == self.max_retries - 1:
                        raise TimeoutError(f"Database connection timed out ({self.query_timeout}s)")
                    logger.warning(f"Connection timed out, retrying ({attempt+1}/{self.max_retries})")
                    
            except (OperationalError, InterfaceError, TimeoutError) as e:
                if attempt == self.max_retries - 1:
                    raise
                logger.warning(f"Failed to acquire connection, retrying ({attempt+1}/{self.max_retries}), error: {e}")
                await asyncio.sleep(self.retry_delay)
    
    async def execute_query(self, query: str, params: Optional[tuple] = None) -> List[Dict]:
        """Execute a query with auto-retry"""
        for attempt in range(self.max_retries):
            try:
                async with self.get_connection() as (conn, cursor):
                    await cursor.execute(query, params or ())
                    return await cursor.fetchall()
            except (OperationalError, InterfaceError, TimeoutError) as e:
                if attempt == self.max_retries - 1:
                    raise
                logger.warning(f"Query failed, retrying ({attempt+1}/{self.max_retries}), error: {e}")
                await asyncio.sleep(self.retry_delay)
    
    async def execute(self, query: str, params: Optional[tuple] = None) -> int:
        """Execute a statement and return affected rows, with auto-retry"""
        for attempt in range(self.max_retries):
            try:
                async with self.get_connection() as (conn, cursor):
                    await cursor.execute(query, params or ())
                    return cursor.rowcount
            except (OperationalError, InterfaceError, TimeoutError) as e:
                if attempt == self.max_retries - 1:
                    raise
                logger.warning(f"Statement failed, retrying ({attempt+1}/{self.max_retries}), error: {e}")
                await asyncio.sleep(self.retry_delay)
    
    async def close(self):
        """Close MySQL client.
        Note: only releases local reference, does not close shared pool."""
        self.pool = None
        self._last_health_check = 0.0
        
    async def ping(self) -> bool:
        """Test whether the database connection is alive"""
        try:
            async with self.get_connection() as (conn, cursor):
                await cursor.execute("SELECT 1")
                result = await cursor.fetchone()
                return result is not None and result.get("1") == 1
        except Exception as e:
            logger.error(f"Database connection test failed: {e}")
            return False
    
    @staticmethod
    async def shutdown():
        """Close all connection pools (called on application exit)"""
        await ConnectionPoolManager.close_all_pools()


def create_mysql_client(config: Optional[Dict[str, Any]] = None) -> AsyncMySQL:
    """MySQL client factory function.

    Args:
        config: Optional config dict. If None, reads database config from ConfigManager.

    Returns:
        AsyncMySQL: MySQL client instance"""
    if config is None:
        # Read database config from config file
        config_manager = ConfigManager()
        config = config_manager.get('database')
        if not config:
            raise ValueError("Unable to read database config from config file")
    
    return AsyncMySQL(config)


async def main():
    """Test main function"""
    # Create MySQL client (auto-reads from config file)
    client = create_mysql_client()
    
    try:
        # Initialize connection
        await client.initialize()
        
        # Test connection
        if await client.ping():
            pass
        
        # Execute query
        res = await client.execute_query("SELECT VERSION() as version")
        
        # Example query using model table/field constants
        query = f"SELECT {ToolFields.TOOL_NAME}, {ToolFields.TOOL_CODE} FROM {TableNames.TOOLS} LIMIT 5"
        tools = await client.execute_query(query)
        
        # View pool statistics
        stats = ConnectionPoolManager.get_pool_stats()
        
    finally:
        await client.close()
        # Close all pools within the same event loop
        await AsyncMySQL.shutdown()


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except Exception as e:
        pass
