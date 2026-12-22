# AgriVibe – Deployment Guide

## 1. Deployment Overview

AgriVibe is designed to run on a Linux virtual server using
Docker Compose.

The deployment consists of three services:

- Frontend: farmer-facing Gradio application.
- Backend: multi-agent orchestration and knowledge retrieval.
- FieldSat: live weather and satellite information.

This guide applies to AWS EC2 or an equivalent cloud virtual
server.

Deployment status: Pending cloud account verification and
server provisioning.

## 2. Recommended Server Configuration

The following is a recommended starting configuration:

| Component | Recommendation |
|---|---|
| Operating system | Ubuntu 24.04 LTS |
| Architecture | x86-64 |
| CPU | 2 virtual CPUs |
| Memory | 4 GB RAM |
| Storage | 60–80 GB |
| Container runtime | Docker Engine |
| Orchestration | Docker Compose v2 |

Resource requirements should be verified during deployment.

## 3. Network Configuration

Configure the cloud firewall or security group as follows:

| Port | Protocol | Source | Purpose |
|---|---|---|---|
| 22 | TCP | Administrator's IP only | SSH |
| 7860 | TCP | Public or approved assessment IPs | Frontend |

Do not expose backend port 8000 or FieldSat port 8001
through the cloud firewall.

Use the cloud firewall as the primary network boundary.
Do not rely solely on a host firewall to restrict
Docker-published ports.

## 4. Connect to the Server

Create an SSH key pair during server provisioning.

Connect from the administrator's computer:

```bash
ssh -i path/to/private-key ubuntu@SERVER_PUBLIC_IP
```

Replace the key path, username and public IP with the actual
server details.

Never commit or share the private SSH key.

## 5. Install Docker

Update the operating system package index:

```bash
sudo apt update
sudo apt install -y git ca-certificates curl
```

Install Docker Engine and Docker Compose v2 using Docker's
official Ubuntu installation instructions:

https://docs.docker.com/engine/install/ubuntu/

Verify the installation:

```bash
sudo docker --version
sudo docker compose version
```

## 6. Clone the Repository

```bash
git clone https://github.com/ThanujaRandima/agrivibes.git
cd agrivibes
git switch main
```

For a private repository, use an authorised Git authentication
method without placing credentials in the repository.

## 7. Environment Configuration

Create the server environment file:

```bash
umask 077
cp .env.example .env
chmod 600 .env
nano .env
```

Configure the required environment variables:

```dotenv
OPENAI_API_KEY=
PINECONE_API_KEY=
COPERNICUS_CLIENT_ID=
COPERNICUS_CLIENT_SECRET=

CHAT_MODEL=openai:gpt-6-luna
JUDGE_MODEL=openai:gpt-6-luna

MODERATION=true
GUARDRAILS=true

LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
LANGFUSE_BASE_URL=https://cloud.langfuse.com
LANGFUSE_ENVIRONMENT=production

FRONTEND_PORT=7860
```

Replace empty credentials with valid values.

Use a model supported by the configured API account and the
actual Langfuse project URL.

Ensure the Pinecone index contains the required knowledge
documents.

Use live FieldSat services and valid Copernicus credentials.
Do not configure production to use automated test fixtures.

The environment file must remain on the server and must
never be committed to Git or copied into a container image.

Verify that .env is ignored by Git:

```bash
git check-ignore .env
```

## 8. Start the Application

Build and start the services:

```bash
sudo docker compose up -d --build
```

Check the container status:

```bash
sudo docker compose ps
```

Inspect service logs:

```bash
sudo docker compose logs --tail=100
```

Confirm that the frontend, backend and FieldSat services
are running and healthy.

Verify that the production backend is not using development
auto-reload.

## 9. Access the Application

Open the following URL from a browser:

```text
http://SERVER_PUBLIC_IP:7860
```

The frontend connects to the backend through the internal
Docker network.

The backend connects to FieldSat through the internal
Docker network.

The Compose configuration specifies a frontend response
timeout of 180 seconds.

If a reverse proxy or load balancer is introduced, its
timeout must also be at least 180 seconds.

For this assessment deployment, avoid entering sensitive
personal information over an unencrypted HTTP connection.

## 10. Deployment Verification

After deployment, verify that:

- The frontend is externally accessible.
- Backend port 8000 is not externally accessible.
- FieldSat port 8001 is not externally accessible.
- SSH access is restricted to the administrator's IP.
- All three containers are running.
- Weather and satellite retrieval use live data.
- English and Sinhala requests function correctly.
- Clarification prevents premature specialist execution.
- Langfuse receives traces from the production environment.

The deployment must be tested before recording it as
successful.

## 11. Cost Control

Before opening the application to assessment users:

- Configure an API spending limit through the API key
  provider where supported.
- Configure usage alerts and restrict API key permissions.
- Configure an AWS budget alert or the equivalent
  monitoring offered by the selected cloud provider.
- Monitor API and infrastructure usage.
- Restrict frontend access to assessment users where
  permitted by the assignment.

Budget alerts must not be treated as guaranteed hard
spending caps.

AWS budget configuration reference:

https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-create.html

Record the actual configured limits and alerts after
provisioning the server.

## 12. Monitoring and Updating

Check application logs:

```bash
sudo docker compose logs -f
```

Update the deployed application:

```bash
git pull origin main
sudo docker compose up -d --build
```

Check container health after each update.

Production conversations should appear in Langfuse with
the production environment identifier.

## 13. Teardown Plan

After assessment and viva requirements are completed:

1. Stop the application:

   ```bash
   sudo docker compose down
   ```

2. Terminate or delete the virtual server.
3. Remove unused billable storage and reserved IP addresses.
4. Revoke deployment-specific API keys if no longer needed.
5. Verify that no unnecessary billable resources remain.

Stopping Docker containers alone does not stop cloud
infrastructure charges.

Preserve the GitHub repository, documentation and
assessment evidence before deleting infrastructure.

## 14. Current Deployment Limitation

The application has been implemented and tested locally.

Cloud deployment has not yet been completed because of
account registration and verification difficulties.

Production acceptance results, the public deployment URL
and production Langfuse trace evidence must be documented
after successful deployment.
