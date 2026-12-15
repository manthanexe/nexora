# Nexora — Hybrid Cloud Deployment Management Platform

Nexora is a web-based Hybrid Cloud Deployment & Orchestration platform that connects **React + Vite**, **FastAPI**, **SQLite**, **Jenkins Pipeline**, **AWS (EC2, Security Groups, Lambda)**, and a **private Oracle VirtualBox Ubuntu VM** from one control plane.

> **Important scope note:** Nexora is an orchestration control plane, not a replacement for AWS, Jenkins, Docker, or VirtualBox. It deploys applications to pre-created targets (an existing EC2 instance, an existing Lambda function, and an existing VirtualBox Ubuntu VM) and never fakes live cloud results.

---

## Architecture

```text
                Browser
                   |
             React + Vite UI  (http://localhost:5173)
                   |
              FastAPI API     (http://localhost:8000)
              /    |     \
          SQLite  AWS    VirtualBox adapter
                  SDK       |
                   |     VBoxManage (host)
             Jenkins API    |
                   |     Ubuntu guest (SSH + UFW)
             Jenkins Pipeline (jenkins/Jenkinsfile)
                   |
          Validate -> Checkout -> Pytest -> Build
                   |
            Deployment Target Router
              /        |         \
          AWS EC2   VirtualBox VM   AWS Lambda
          SSH +     SSH + Docker    ZIP + Lambda API
          Docker
              \
        Authenticated callback -> POST /api/internal/deployments/{id}/events
```

### Core Design & Security Rules
- **React never sees secrets:** AWS keys, Jenkins API tokens, callback secrets, and SSH keys live only in backend `.env` or Jenkins Credentials. `/api/config` exposes readiness booleans and non-secret identifiers only.
- **Adapter pattern:** `EC2Target`, `VirtualBoxTarget`, and `LambdaTarget` inherit from `BaseTargetAdapter` (`backend/app/adapters/base.py`), making new providers easy to add later without rewriting routers or UI pages.
- **Input allowlists:** Mode/target combinations (`public -> aws_ec2`, `private -> virtualbox`, `hybrid -> both`, `lambda -> aws_lambda`), repository URLs (`file://`, `localhost`, `127.0.0.1`, `169.254.169.254` blocked), branch names, deterministic image tags (bare `latest` rejected), ports (`1..65535`), and CIDRs are validated on both FastAPI and Jenkins.
- **Safe firewall policy:** TCP port 22 from `0.0.0.0/0` or `::/0` is rejected. Broad public rules require explicit confirmation (`confirm_public_exposure: true`). UFW edits never flush the firewall and protect configured admin SSH access.
- **No arbitrary shell execution:** `VirtualBoxTarget` executes only allowlisted `VBoxManage` subcommands via argument arrays (`shell=False`) and validated UFW commands.

---

## Repository Structure

```text
nexora/
├── .env.example                 # Environment variable template (placeholders only)
├── .gitignore                   # Ignores .env, keys, venvs, SQLite DBs, node_modules, build outputs
├── docker-compose.yml           # Optional localhost-bound Jenkins LTS container helper
├── PROGRESS.md                  # Honest checklist of verified vs pending items
├── README.md                    # Setup, run, test, and demo instructions
├── task.md                      # Project specification and requirements
├── backend/
│   ├── requirements.txt
│   ├── pytest.ini
│   ├── app/
│   │   ├── main.py              # FastAPI app, restricted CORS, error handling
│   │   ├── config.py            # Settings & non-secret public readiness payload
│   │   ├── database.py          # SQLite/SQLAlchemy engine & session bootstrap
│   │   ├── models.py            # Deployment, SecurityRule, SecurityRuleAuditLog
│   │   ├── schemas.py           # Strict Pydantic v2 schemas
│   │   ├── security_policy.py   # URL, branch, CIDR, SSH, and secret-redaction helpers
│   │   ├── dependencies.py
│   │   ├── adapters/            # EC2Target, VirtualBoxTarget, LambdaTarget, TargetRegistry
│   │   ├── services/            # JenkinsService, DeploymentService, SecurityService
│   │   └── routers/             # health, targets, deployments, security
│   └── tests/                   # FastAPI, policy, mocked adapter, and mocked Jenkins tests
├── frontend/
│   ├── package.json
│   ├── vite.config.js
│   ├── eslint.config.js
│   └── src/
│       ├── api/client.js        # Single centralized API client
│       ├── components/          # Layout, StatusBadge, ConfirmModal, DeploymentDetailModal
│       └── pages/               # Overview, NewDeployment, Deployments, SecurityRules, Settings
├── jenkins/
│   └── Jenkinsfile              # Declarative parameterised pipeline
├── scripts/
│   └── remote-deploy.sh         # Safe remote docker load/run/health-check script
├── sample-app/                  # Flask demo app + Dockerfile + pytest tests
└── sample-lambda/               # Python AWS Lambda demo handler + pytest tests
```

---

## Prerequisites

- **Local control plane:** Python 3.11+ (tested on Python 3.15.1), Node.js 20+ & npm, Git, OpenSSH client.
- **Docker:** Docker Desktop (Windows) or Docker Engine (Linux/WSL2) for building/testing `sample-app` and Jenkins builds.
- **Jenkins LTS:** Native Jenkins in Ubuntu/WSL2 (recommended) or `docker compose up -d` using `docker-compose.yml` (bound to `127.0.0.1:8080`).
- **Targets (for live cloud/VM demos):**
  - Existing AWS EC2 Ubuntu/Amazon Linux instance with Docker installed + Security Group + SSH key.
  - Existing Oracle VirtualBox Ubuntu Server VM with host-only/bridged networking, SSH, Docker, and UFW.
  - Existing AWS Lambda Python function (e.g. `bridgeops-demo-function`) + least-privilege IAM permissions.

---

## Local Setup & Run Commands (No Cloud Credentials Required)

### 1. Configure environment file
Copy `.env.example` to `.env` and keep placeholders for unconfigured integrations:

```powershell
Copy-Item .env.example .env
```

### 2. Backend setup & start (Windows PowerShell)

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

API docs will be available at `http://localhost:8000/docs`.

### 3. Frontend setup & start (Windows PowerShell)

```powershell
cd frontend
npm install
npm run dev
```

Open the dashboard at `http://localhost:5173`.

---

## Automated Tests & Build Verification

Run all Python unit tests (`sample-app`, `sample-lambda`, and `backend`):

```powershell
backend\.venv\Scripts\python.exe -m pytest sample-app\tests sample-lambda\tests backend\tests -v
```

Run frontend lint and production build checks:

```powershell
cd frontend
npm run lint
npm run build
```

Test the `sample-app` Docker container locally (requires Docker Desktop/Engine running):

```powershell
docker build -t bridgeops-sample-app:local-smoke sample-app
docker run -d --name bridgeops-sample-smoke -p 8000:8000 -e APP_VERSION=local-smoke bridgeops-sample-app:local-smoke
curl.exe -fsS http://localhost:8000/health
docker rm -f bridgeops-sample-smoke
```

---

## Environment Variables (`.env.example`)

| Variable | Purpose | Default / Example |
|---|---|---|
| `APP_ENV` | Backend environment label | `development` |
| `API_HOST` / `API_PORT` | FastAPI bind address and port | `0.0.0.0` / `8000` |
| `DATABASE_URL` | SQLAlchemy DB connection string | `sqlite:///./bridgeops.db` |
| `FRONTEND_ORIGIN` | Allowed CORS origin(s) for React UI | `http://localhost:5173` |
| `ALLOWED_REPO_PREFIXES` | Comma-separated Git URL allowlist | `https://github.com/` |
| `JENKINS_URL` | Jenkins base URL | `http://localhost:8080` |
| `JENKINS_JOB` | Jenkins Pipeline job name | `bridgeops-deploy` |
| `JENKINS_USER` | Jenkins API username | `bridgeops-api-user` |
| `JENKINS_API_TOKEN` | Jenkins API token (keep secret) | `replace_me` |
| `JENKINS_CALLBACK_TOKEN` | Shared HMAC secret for `/api/internal/...` callbacks | `replace_with_long_random_secret` |
| `BACKEND_CALLBACK_URL` | FastAPI base URL reachable from Jenkins | `http://host.docker.internal:8000` |
| `AWS_REGION` | AWS region | `ap-south-1` |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | Least-privilege IAM credentials (prefer IAM role if hosted on AWS) | empty |
| `AWS_EC2_INSTANCE_ID` | Pre-created EC2 instance ID | empty |
| `AWS_EC2_HOST` | Public IP/DNS of EC2 instance | empty |
| `AWS_EC2_SSH_USER` | SSH username on EC2 | `ubuntu` |
| `AWS_EC2_APP_PORT` | Host port mapped to container port 8000 on EC2 | `8000` |
| `AWS_SECURITY_GROUP_ID` | EC2 Security Group ID managed by Security page | empty |
| `AWS_LAMBDA_FUNCTION_NAME` | Pre-created Lambda function name | `bridgeops-demo-function` |
| `VBOXMANAGE_PATH` | Optional explicit path to `VBoxManage` | auto-detected |
| `VIRTUALBOX_VM_NAME` | Pre-created VirtualBox VM name | `BridgeOps-Ubuntu` |
| `VIRTUALBOX_AUTO_START` | Start powered-off VM headlessly during pre-deploy | `false` |
| `PRIVATE_VM_HOST` | Host-only/bridged IP of Ubuntu guest | empty |
| `PRIVATE_VM_SSH_USER` / `PRIVATE_VM_SSH_PORT` | SSH user and port on Ubuntu guest | `bridgeops` / `22` |
| `PRIVATE_VM_APP_PORT` | Host port mapped to container port 8000 on guest | `8000` |
| `PRIVATE_VM_SSH_KEY_PATH` | Local SSH private key path for backend UFW SSH calls | empty |
| `PRIVATE_VM_ADMIN_CIDR` | Trusted admin CIDR protected from UFW SSH lockout | empty |
| `AWS_EC2_SSH_CREDENTIAL_ID` | Jenkins credential ID for EC2 SSH private key | `aws-ec2-ssh-key` |
| `PRIVATE_VM_SSH_CREDENTIAL_ID` | Jenkins credential ID for VirtualBox SSH private key | `private-vm-ssh-key` |

---

## Manual Infrastructure Setup Guides

### A. Jenkins LTS Setup (`bridgeops-deploy`)
1. Install Jenkins LTS natively on Ubuntu/WSL2 (recommended so `docker`, `ssh`, `scp`, and `aws` are directly available) or launch `docker compose up -d` (bound strictly to `127.0.0.1:8080`).
2. Install only required plugins: **Pipeline**, **Git**, **SSH Agent**.
3. Create Jenkins Credentials (`Manage Jenkins -> Credentials`):
   - `aws-ec2-ssh-key` (SSH Username with private key for EC2)
   - `private-vm-ssh-key` (SSH Username with private key for VirtualBox VM)
   - `bridgeops-callback-token` (Secret text matching `JENKINS_CALLBACK_TOKEN` in `.env`)
   - AWS credentials if Jenkins runs `aws lambda update-function-code`
4. Create a dedicated Jenkins user (`bridgeops-api-user`) with an API token and grant it Build/Read permissions only on `bridgeops-deploy`.
5. Configure global Jenkins environment variables (`BACKEND_CALLBACK_URL`, `AWS_EC2_HOST`, `AWS_EC2_SSH_USER`, `AWS_EC2_APP_PORT`, `PRIVATE_VM_HOST`, `PRIVATE_VM_SSH_USER`, `PRIVATE_VM_APP_PORT`, `AWS_REGION`, `AWS_LAMBDA_FUNCTION_NAME`, `ALLOWED_REPO_PREFIXES`).
6. Create Pipeline job `bridgeops-deploy` -> **Pipeline script from SCM** -> Git -> Repository URL -> Script Path `jenkins/Jenkinsfile`.

### B. AWS EC2, Security Group & Least-Privilege IAM
1. Launch a small Ubuntu/Amazon Linux EC2 instance and install Docker (`sudo apt install -y docker.io && sudo usermod -aG docker ubuntu`).
2. Configure Security Group inbound rules: allow TCP `8000` (or `80`) as needed, and TCP `22` **only** from your trusted `/32` IP (never `0.0.0.0/0`).
3. Create a least-privilege IAM policy scoped strictly to your instance, Security Group, and Lambda function:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["ec2:DescribeInstances", "ec2:DescribeSecurityGroups"],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": ["ec2:AuthorizeSecurityGroupIngress", "ec2:RevokeSecurityGroupIngress"],
      "Resource": "arn:aws:ec2:REGION:ACCOUNT_ID:security-group/SG_ID"
    },
    {
      "Effect": "Allow",
      "Action": ["lambda:UpdateFunctionCode", "lambda:GetFunctionConfiguration"],
      "Resource": "arn:aws:lambda:REGION:ACCOUNT_ID:function:bridgeops-demo-function"
    }
  ]
}
```

### C. VirtualBox Private Ubuntu Server VM
1. Install Oracle VirtualBox and create an Ubuntu Server VM (`BridgeOps-Ubuntu`).
2. Attach a **Host-Only Adapter** (or Bridged Adapter) so Jenkins and FastAPI can reach the guest IP directly.
3. Inside the Ubuntu guest:
   - Install OpenSSH (`sudo apt install -y openssh-server`) and copy your public key to `~/.ssh/authorized_keys`.
   - Install Docker (`sudo apt install -y docker.io && sudo usermod -aG docker bridgeops`).
   - Enable UFW safely (`sudo ufw allow from <HOST_ADMIN_IP>/32 to any port 22 proto tcp` then `sudo ufw enable`).
   - Allow passwordless `sudo -n ufw` for the `bridgeops` user in `/etc/sudoers.d/bridgeops-ufw`:
     `bridgeops ALL=(root) NOPASSWD: /usr/sbin/ufw`

### D. AWS Lambda Test Invocation
Lambda deployments update code only and do not expose a public URL unless API Gateway / Function URL is configured separately. Test via AWS CLI:

```bash
aws lambda invoke --region ap-south-1 --function-name bridgeops-demo-function --payload '{"action":"ping"}' --cli-binary-format raw-in-base64-out response.json
cat response.json
```

---

## 3–5 Minute Demo Script

1. **Overview (`0:30`):** Open `http://localhost:5173` -> Overview page. Point out real SQLite deployment counts, Jenkins status, and target health cards (`AWS EC2`, `VirtualBox VM`, `AWS Lambda`).
2. **Public EC2 Deployment (`1:15`):** Go to **New Deployment**, enter project name, Git repo URL, branch `main`, select **Public Cloud — AWS EC2**, and click **Deploy via Jenkins**. Watch the modal poll `queued -> running -> success`, open the Jenkins build URL, and open `http://<AWS_EC2_HOST>:8000` and `/health`.
3. **Private VirtualBox Deployment (`1:00`):** Create a **Private Cloud — VirtualBox VM** deployment. Show the running container on the private guest IP (`http://<PRIVATE_VM_HOST>:8000/health`).
4. **Hybrid / Lambda (`0:45`):** Trigger **Hybrid** to deploy the same deterministic `IMAGE_TAG` to both targets, or **Lambda** and run `aws lambda invoke` to show the JSON response.
5. **Security Rules & Policy Guard (`1:00`):** Open **Security Rules**, attempt to save TCP `22` from `0.0.0.0/0` to show the Safe SSH policy rejection (`HTTP 422`), then save/apply a valid app rule and inspect the Audit Log.

---

## Limitations & Next Steps
- Live cloud/VM/Jenkins runs depend on operator-supplied AWS credentials, a running Jenkins controller, and a provisioned Ubuntu VirtualBox VM.
- Future extensions (out of scope for the 2-day MVP): Terraform provisioning, Amazon ECR registry support, PostgreSQL + Alembic migrations, user RBAC, and Azure/GCP/KVM adapters.
