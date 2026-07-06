# Mem0 自托管部署

基于 [Mem0](https://github.com/mem0ai/mem0) 的本地自托管记忆服务部署。

## 架构

```
Mem0 Server (FastAPI)
├── PostgreSQL + pgvector (向量存储 + 应用数据)
├── LLM: openai/gpt-oss-20b (NVIDIA NIM API)
└── Embedder: bge-m3 (本地服务)
```

## 服务地址

| 服务 | 地址 |
|------|------|
| API | http://localhost:8888 |
| API Docs | http://localhost:8888/docs |
| Dashboard | http://localhost:3001 |
| PostgreSQL | localhost:8432 |

## 快速开始

### 1. 启动服务

```bash
cd server
docker compose up -d
```

### 2. 配置 LLM 和 Embedder

```bash
curl -X POST http://localhost:8888/configure \
  -H "Content-Type: application/json" \
  -d '{
    "llm": {
      "provider": "openai",
      "config": {
        "model": "openai/gpt-oss-20b",
        "openai_base_url": "https://integrate.api.nvidia.com/v1",
        "api_key": "your-nvidia-api-key",
        "temperature": 0.2,
        "max_tokens": 4096
      }
    },
    "embedder": {
      "provider": "openai",
      "config": {
        "model": "bge-m3",
        "api_key": "x",
        "openai_base_url": "http://host.docker.internal:6335/v1",
        "embedding_dims": 1024
      }
    }
  }'
```

### 3. 测试服务

```bash
# 添加记忆
curl -X POST http://localhost:8888/memories \
  -H "Content-Type: application/json" \
  -d '{"messages": [{"role": "user", "content": "我喜欢编程"}], "user_id": "test"}'

# 搜索记忆
curl -X POST http://localhost:8888/search \
  -H "Content-Type: application/json" \
  -d '{"query": "编程", "filters": {"user_id": "test"}}'
```

## 配置说明

### LLM 配置

支持任意 OpenAI 兼容 API：
- NVIDIA NIM API
- OpenAI API
- Anthropic API
- 本地 Ollama
- 其他兼容服务

### Embedder 配置

默认使用本地 bge-m3 服务（端口 6335），也支持：
- OpenAI text-embedding-3-small
- NVIDIA embed-qa-4
- 其他 OpenAI 兼容嵌入服务

### 向量存储

使用 PostgreSQL + pgvector，支持：
- 语义搜索
- BM25 混合搜索
- 实体链接
- 元数据过滤

## 数据备份

### 自动备份

WSL systemd timer 每天开机后自动执行备份：
- 备份目录：`D:\mem0_backup\`
- 保留策略：最近 2 天
- 备份格式：`.tar.gz`（gzip -9 高压缩）

### 手动备份

```powershell
powershell.exe -ExecutionPolicy Bypass -File D:\mem0_backup\backup_mem0.ps1
```

### 恢复数据

```powershell
powershell.exe -ExecutionPolicy Bypass -File D:\mem0_backup\restore_mem0.ps1
```

## 相关文件

```
D:\Users\jiaod\Desktop\mem0-main\
├── server/
│   ├── docker-compose.yaml      # Docker 编排
│   ├── .env                     # 环境配置
│   └── main.py                  # API 服务
├── D:\mem0_backup\
│   ├── backup_mem0.ps1          # 备份脚本
│   ├── restore_mem0.ps1         # 恢复脚本
│   └── mem0-pgvector-*.tar.gz   # 备份文件
└── D:\jiaod\.codex\skills\mem0-service\
    └── SKILL.md                 # Mem0 Skill 文档
```

## 故障排查

### 容器启动失败

```bash
# 检查容器状态
docker compose ps

# 查看日志
docker logs mem0-dev-mem0-1

# 重启服务
docker compose restart
```

### 搜索无结果

1. 确认 `user_id` 正确
2. 检查 LLM 配置是否正确
3. 查看 API 日志

### Dashboard 无法访问

1. 确认端口 3001 未被占用
2. 检查 CORS 配置：`DASHBOARD_URL=http://localhost:3001`
3. 重启 mem0 容器

## 技术栈

- **后端**: FastAPI + Python 3.12
- **数据库**: PostgreSQL 17 + pgvector
- **前端**: Next.js 15 + React 19 + TailwindCSS
- **容器**: Docker + Docker Compose
- **备份**: WSL systemd + Docker 卷快照

## 许可证

基于 [Mem0](https://github.com/mem0ai/mem0) (Apache-2.0 License) 部署。
