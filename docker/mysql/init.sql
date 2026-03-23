-- MCP Remote 数据库初始化脚本

CREATE DATABASE IF NOT EXISTS mcp DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE mcp;

-- 系统工具表
CREATE TABLE IF NOT EXISTS `tools` (
  `id` int NOT NULL AUTO_INCREMENT,
  `tool_name` varchar(100) NOT NULL COMMENT '工具名称',
  `tool_code` varchar(100) NOT NULL COMMENT '工具唯一编码',
  `tool_type` enum('system','group','user','product') NOT NULL COMMENT '工具类型',
  `category` varchar(50) DEFAULT NULL COMMENT '工具分类',
  `description` text COMMENT '工具描述',
  `user_parameters` json DEFAULT NULL COMMENT '参数JSON Schema定义',
  `allow_custom_params` tinyint DEFAULT '0' COMMENT '是否允许自定义参数',
  `param_description` json DEFAULT NULL COMMENT '参数描述JSON',
  `code` text COMMENT '代码模板',
  `owner` varchar(100) NOT NULL DEFAULT 'admin' COMMENT '创建人',
  `is_active` tinyint DEFAULT '1' COMMENT '是否激活',
  `is_public` tinyint DEFAULT '0' COMMENT '是否公开',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP,
  `updated_at` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `idx_tool_code` (`tool_code`),
  KEY `idx_tool_type` (`tool_type`),
  KEY `idx_category` (`category`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='系统工具表';

-- 用户账号表
CREATE TABLE IF NOT EXISTS `users` (
  `id` int NOT NULL AUTO_INCREMENT,
  `user_id` varchar(100) NOT NULL COMMENT '用户唯一标识',
  `email` varchar(128) DEFAULT NULL COMMENT '用户邮箱',
  `salt` char(64) NOT NULL COMMENT '密码加密盐值',
  `password_hash` char(128) NOT NULL COMMENT '加密后的密码哈希',
  `role` varchar(50) NOT NULL DEFAULT 'user' COMMENT '用户角色: admin/user/guest',
  `is_active` tinyint NOT NULL DEFAULT '1' COMMENT '是否激活',
  `last_login_at` datetime DEFAULT NULL COMMENT '最后登录时间',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP,
  `updated_at` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `idx_user_id` (`user_id`),
  UNIQUE KEY `idx_email` (`email`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='用户账号表';

-- 用户Token存储表
CREATE TABLE IF NOT EXISTS `user_tokens` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `user_id` varchar(100) NOT NULL COMMENT '关联用户ID',
  `token_value` varchar(255) NOT NULL COMMENT 'Token值',
  `token_type` varchar(20) NOT NULL DEFAULT 'access' COMMENT 'Token类型',
  `is_revoked` tinyint NOT NULL DEFAULT '0' COMMENT '是否已撤销',
  `expires_at` datetime NOT NULL COMMENT '过期时间',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP,
  `updated_at` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_token_value` (`token_value`),
  KEY `idx_user_type` (`user_id`, `token_type`),
  KEY `idx_expires` (`expires_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='用户Token存储表';

-- 用户工具实例记录表
CREATE TABLE IF NOT EXISTS `user_tool` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `user_id` varchar(100) NOT NULL COMMENT '用户唯一标识',
  `tool_code` varchar(100) NOT NULL COMMENT '对应的工具编码',
  `instance_name` varchar(100) NOT NULL COMMENT '用户自定义实例名称',
  `instance_description` text COMMENT '用户自定义实例描述',
  `instance_config` json NOT NULL COMMENT '实例配置参数',
  `instance_param_description` json DEFAULT NULL COMMENT '自定义参数描述',
  `is_active` tinyint NOT NULL DEFAULT '1' COMMENT '是否激活',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP,
  `updated_at` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_user_tool_instance` (`user_id`, `tool_code`, `instance_name`),
  KEY `idx_tool_code` (`tool_code`),
  KEY `idx_created_at` (`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='用户工具实例记录表';

-- 插入默认 admin 用户（已存在则跳过）
-- 邮箱: admin@mcp.local  密码: 123456
-- 密码使用 pbkdf2_hmac sha256, 200000 iterations
INSERT IGNORE INTO `users` (`user_id`, `email`, `salt`, `password_hash`, `role`, `is_active`)
VALUES (
  'admin',
  'admin@mcp.local',
  '558ef227d4713a0d866dbfc81a8070ba765379eb18f0289a5a96e7e190c159fc',
  'a5ae5ebb6c3f34489e1e34605fec21af5d83e40c891e9ab1639c0b1171d70673',
  'admin',
  1
);

-- Example: MySQL management tool
-- Demonstrates how to create a system tool with user_parameters and code
INSERT IGNORE INTO `tools` (
  `tool_name`, `tool_code`, `tool_type`, `category`, `description`,
  `user_parameters`, `allow_custom_params`, `param_description`,
  `code`, `owner`, `is_active`, `is_public`
) VALUES (
  'manage_mysql',
  'manage_mysql',
  'system',
  'utility',
  'Execute SQL statements asynchronously with configurable MySQL connection.',
  '{"db": "Database name", "port": "Port", "password": "Password", "MYSQL_HOST": "MySQL host address", "MYSQL_USER": "MySQL username"}',
  0,
  '{"sql": "Full SQL statement to execute. Supports SELECT, INSERT, UPDATE, DELETE, SHOW, DESC, etc."}',
  'from pydantic import Field\nimport aiomysql\nasync def manage_mysql(\n    sql: str = Field(\n        ..., \n        description=parameters.get(''sql'')\n    )\n):\n    \"\"\"\n    Execute SQL statements asynchronously with configurable connection.\n    \"\"\"\n    mysql_config = {\n        \"host\": config.get(\"MYSQL_HOST\", \"localhost\"),\n        \"user\": config.get(\"MYSQL_USER\", \"root\"),\n        \"password\": config.get(\"password\", \"\"),\n        \"db\": config.get(\"db\", \"test_db\"),\n        \"port\": int(config.get(\"port\", 3306)),\n        \"autocommit\": True\n    }\n    conn = None\n    try:\n        conn = await aiomysql.connect(**mysql_config)\n        async with conn.cursor(aiomysql.DictCursor) as cursor:\n            await cursor.execute(sql)\n            upper_sql = sql.strip().upper()\n            if upper_sql.startswith((\"SELECT\", \"SHOW\", \"DESC\", \"EXPLAIN\")):\n                result = await cursor.fetchall()\n            else:\n                result = {\n                    \"status\": \"success\",\n                    \"affected_rows\": cursor.rowcount,\n                    \"last_insert_id\": cursor.lastrowid\n                }\n            return result\n    except Exception as e:\n        return {\"status\": \"error\", \"message\": f\"MySQL Error: {str(e)}\"}\n    finally:\n        if conn:\n            conn.close()',
  'admin',
  1,
  0
);
