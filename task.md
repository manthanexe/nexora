BridgeOps Dashboard (React UI): http://localhost:5173
FastAPI Backend & Interactive API Docs: http://127.0.0.1:8000/docs
Jenkins CI/CD Dashboard: http://localhost:8080
Username: bridgeops-admin
Password: 79ba481e0d1bf9a7b0f58d843e7b99cb

docker compose up -d

& "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" startvm BridgeOps-Ubuntu --type headless

cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000

cd frontend
npm run dev
