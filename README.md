# IRPST - Intelligent Route Planning System

智能路线规划系统（Intelligent Route Planning System）是一个面向城市短时出行场景的全栈应用。系统通过大模型意图识别、本地 RAG 检索、地理约束排序和多轮上下文继承，为用户生成可执行、可解释、可导出的个性化路线方案。

## Project Structure

```text
hackathon/
├── generate_data/          # 模拟数据生成脚本与生成结果
│   ├── generate_data.py
│   ├── mock_pois.json
│   ├── mock_ugcs.json
│   └── mock_user_profiles.json
└── server/                 # 前后端主项目
    ├── backend/            # FastAPI 后端
    ├── frontend/           # Vue 3 前端
    └── docs/               # 项目说明与技术报告
```

## Core Features

- 用户注册、登录与画像持久化
- 独立路线窗口与多会话历史管理
- 同一窗口内多轮对话记忆与约束继承
- 基于时间、预算、区域、偏好的智能路线规划
- 本地 POI / UGC 数据驱动的检索增强推荐
- 地图联动、时间线展示、地点详情查看
- Markdown / PDF 方案导出

## Tech Stack

- Frontend: Vue 3, TypeScript, Vite, Pinia, Leaflet
- Backend: FastAPI, Pydantic, SQLite
- LLM: LongCat-2.0-Preview (OpenAI-compatible API)
- Retrieval: Local RAG over POI and UGC data

## Quick Start

### 1. Generate / inspect local data

```bash
cd generate_data
python3 generate_data.py
```

### 2. Start backend

```bash
cd server/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### 3. Start frontend

```bash
cd server/frontend
npm install
npm run dev -- --host 0.0.0.0 --port 5173
```

## Environment Variables

Backend uses `server/backend/.env`.
A sanitized template is provided in `server/backend/.env.example`.

## Documentation

- `server/docs/功能说明报告.md`
- `server/docs/智能路线规划系统报告.docx`

