# Intelligent Route Planner

本目录是智能路线规划系统的前后端分离实现。

## Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

默认会优先读取 `backend/app/data/*.json`，如果该目录没有数据，会回退到项目上层的 `generate_data/*.json`。

## Frontend

```bash
cd frontend
npm install
npm run dev -- --host 0.0.0.0
```

前端默认请求 `http://localhost:8000/api`，可通过 `VITE_API_BASE_URL` 覆盖。

