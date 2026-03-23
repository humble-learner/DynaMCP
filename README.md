# DynaMCP

A dynamic MCP (Model Context Protocol) tool management and distribution platform. Supports user-defined tools, system tool subscriptions, role-based access control, and real-time tool delivery to AI clients via SSE.

## ✨ Features

- **MCP SSE Service** — Dynamically creates isolated MCP instances per user, delivering tools in real-time over SSE
- **System Tools** — Admin-maintained public tools that any user can subscribe to with custom parameters
- **User Tools** — Privately created, edited, and tested tools per user
- **Tool Subscription** — Subscribe to system tools and generate personal instances with parameter customization
- **Access Control** — Role-based permissions (admin / user / guest)
- **User Management** — Admins can manage roles, reset passwords, and delete users
- **Token Authentication** — MCP service uses token auth; API service uses JWT Bearer tokens
- **i18n** — Frontend supports Chinese / English switching

## 🏗️ Architecture

```
┌──────────────┐     ┌──────────────────┐     ┌─────────┐
│   Frontend   │────▶│  Backend API     │────▶│  MySQL  │
│  (Nginx:80)  │     │  (FastAPI:8002)  │     │ (:3306) │
└──────────────┘     └──────────────────┘     └─────────┘
                     ┌──────────────────┐          │
  AI Client ────────▶│  MCP SSE Service │──────────┘
                     │  (Starlette:8009)│
                     └──────────────────┘
```

| Service | Port | Description |
|---------|------|-------------|
| Frontend | 8003 (→ Nginx 80) | Vue 3 SPA |
| Backend API | 8002 | FastAPI — auth & tool management |
| MCP Service | 8009 | SSE real-time service with token auth |
| MySQL | 3306 | Data storage |

## 📁 Project Structure

```
mcp_remote/
├── tool_service.py         # Backend API (FastAPI)
├── remote.py               # MCP SSE service (Starlette)
├── async_mysql.py          # Async MySQL connection pool
├── connection_config.py    # Config manager (singleton)
├── user_tool.py            # User tool business logic
├── system_tool.py          # System tool business logic
├── create_tool_manager.py  # Tool creation manager
├── tool_parser.py          # Tool code compiler
├── config.yaml             # Configuration (database + SQL)
├── models/
│   └── models.py           # Pydantic data models
├── frontend/
│   ├── index.html          # Main page
│   ├── simple_login.html   # Login page (login/register/change password)
│   ├── app.js              # Vue app entry
│   ├── system_tools.js     # System tools module
│   ├── user_tools.js       # User tools module
│   ├── create_tools.js     # Tool creation module
│   ├── admin_tools.js      # Admin module
│   ├── i18n.js             # Internationalization
│   └── styles.css          # Styles
├── docker/
│   ├── Dockerfile.backend  # Backend image
│   ├── Dockerfile.mcp      # MCP service image
│   ├── Dockerfile.frontend # Frontend image
│   ├── config.docker.yaml  # Docker environment config
│   ├── mysql/init.sql      # Database initialization
│   └── nginx/nginx.conf    # Nginx config
├── docker-compose.yml      # Container orchestration
├── pyproject.toml          # Python project config
└── requirements.txt        # Python dependencies
```

## 🚀 Quick Start

### Docker Deployment (Recommended)

```bash
# 1. Copy environment variables
cp .env.example .env
# Edit .env to set passwords and secrets

# 2. Start all services
docker-compose up -d

# 3. Access
# Frontend: http://localhost:8003
# API Docs: http://localhost:8002/docs
# MCP:      http://localhost:8009/sse
```

Default admin account: `admin@mcp.local` / `123456`


### MCP Config
```json
    "sse": {
      "type": "sse",
      "url": "http://localhost:8009/sse",
      "headers": {
        "token": "{token from gui}"
      }
    }
```

### Local Development

```bash
# 1. Create virtual environment
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux/Mac
source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure database
# Edit database connection in config.yaml
# Run docker/mysql/init.sql to initialize schema

# 4. Start backend
python tool_service.py      # :8002

# 5. Start MCP service
python remote.py            # :8009

# 6. Start frontend (requires Node.js)
cd frontend && node server.js  # :8003
```

## 📡 API Reference

### Authentication

| Method | Path | Description |
|--------|------|-------------|
| POST | `/auth/register` | Register a new user |
| POST | `/auth/login` | Login, returns Bearer Token |
| GET | `/auth/me` | Current user info |
| GET | `/auth/user-token` | Get MCP Token |
| PUT | `/auth/change-password` | Change password |

### Tools

| Method | Path | Description |
|--------|------|-------------|
| GET | `/system-tools` | List system tools |
| POST | `/subscribe-tool` | Subscribe to a system tool |
| GET | `/user-tools/{user_id}` | List subscribed tools |
| PUT | `/user-tools/{user_id}/{tool_id}` | Update tool config |
| POST | `/create-tool` | Create a custom tool |
| POST | `/test-tool-code` | Test tool code |

### Admin

| Method | Path | Description |
|--------|------|-------------|
| GET | `/admin/users` | List all users |
| PUT | `/admin/users/{id}/role` | Update user role |
| DELETE | `/admin/users/{id}` | Delete user |
| PUT | `/admin/users/{id}/reset-password` | Reset password (to 123456) |
| GET | `/admin/system-tool/{code}` | Get system tool details |
| PUT | `/admin/system-tool/{code}` | Edit system tool |
| DELETE | `/admin/system-tool/{code}` | Delete system tool |

### MCP SSE Service

| Method | Path | Header | Description |
|--------|------|--------|-------------|
| GET | `/sse` | `Authorization: Bearer <mcp_token>` | SSE connection |
| POST | `/messages/` | `Authorization: Bearer <mcp_token>` | Send message |
| GET | `/health` | — | Health check |

## 🔐 Authentication Flow

```
1. User logs in → receives JWT Bearer Token (12h expiry)
2. Calls /auth/user-token → receives MCP Token (30-day expiry, stored in user_tokens table)
3. AI client connects to SSE service using MCP Token
```

## 🛠️ Tech Stack

- **Backend**: Python 3.12+ / FastAPI / Starlette / aiomysql
- **Frontend**: Vue 3 (CDN) / Native ES Modules
- **Database**: MySQL 8.0
- **Protocol**: MCP (Model Context Protocol) over SSE
- **Deployment**: Docker / Docker Compose / Nginx

## 📄 License

MIT
