# AgriVibe

AgriVibe is a multi-agent agricultural AI assistant designed
to support Sri Lankan farmers with weather information,
crop conditions, agricultural knowledge and evidence-based
recommendations.

## Implemented Extensions

### Case 5 – Ask First

- Structured question classification.
- Mandatory information validation.
- Registered field identification.
- Multi-turn clarification.
- Maximum of two consecutive clarification questions.
- Farmer field memory.
- Safe fallback responses.

### Case 7 – Sinhala Language Layer

- English and Sinhala language detection.
- Sinhala-to-English input translation.
- English-to-Sinhala response translation.
- Mixed-language conversation support.
- Translation integrity validation.
- Safe fallback when translation validation fails.

## Requirements

- Python 3.12
- uv package manager
- Docker with Docker Compose v2
- OpenAI API access
- Pinecone account and populated knowledge index
- Copernicus Data Space OAuth credentials
- Langfuse account for production observability

## Project Structure

```text
agrivibes/
├── backend/        # Multi-agent backend and evaluations
├── fieldsat/       # Weather and satellite data service
├── frontend/       # Farmer-facing Gradio interface
├── docs/           # Extension and evaluation documentation
├── .github/        # GitHub Actions workflows
├── .env.example    # Environment variable template
├── compose.yaml    # Multi-service deployment configuration
└── README.md
```

## Environment Configuration

Create a `.env` file in the project root using
`.env.example` as the starting template.

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

On Linux:

```bash
cp .env.example .env
```

Do not overwrite an existing configured `.env` file.

Configure the following variables as required:

| Variable | Description |
|---|---|
| OPENAI_API_KEY | OpenAI API authentication |
| PINECONE_API_KEY | Pinecone knowledge retrieval authentication |
| COPERNICUS_CLIENT_ID | Copernicus OAuth client identifier |
| COPERNICUS_CLIENT_SECRET | Copernicus OAuth client secret |
| CHAT_MODEL | Language model used by the application |
| JUDGE_MODEL | Language model used for evaluation |
| PINECONE_INDEX | Knowledge index name; default fieldoracle |
| EMBEDDING_MODEL | Embedding model; default text-embedding-3-small |
| MODERATION | Enables input moderation; default true |
| GUARDRAILS | Enables application guardrails; default true |
| LANGFUSE_PUBLIC_KEY | Langfuse public project key |
| LANGFUSE_SECRET_KEY | Langfuse secret project key |
| LANGFUSE_BASE_URL | Langfuse service URL |
| LANGFUSE_ENVIRONMENT | Trace environment, development or production |
| FRONTEND_PORT | Published frontend port; default 7860 |

The recorded golden evaluations used:

```dotenv
CHAT_MODEL=openai:gpt-6-luna
JUDGE_MODEL=openai:gpt-6-luna
```

Use model identifiers that are available through your
configured API access.

The Case 5 and Case 7 extensions do not require additional
API credentials or separate model configuration variables.

Never commit the actual `.env` file or API credentials.

## Run with Docker Compose

From the project root:

```bash
docker compose up -d --build
```

Check the running services:

```bash
docker compose ps
```

Open the application:

http://localhost:7860

View service logs:

```bash
docker compose logs -f
```

Stop the application:

```bash
docker compose down
```

Docker Compose configures communication between the
frontend, backend and FieldSat services automatically.

Only the frontend port is published by the Compose file.

## Run Locally without Docker

Open three separate terminal windows.

### FieldSat

```bash
cd fieldsat
uv sync
uv run --python 3.12 --env-file ../.env fieldsat --transport http --port 8001
```

### Backend

```bash
cd backend
uv sync
uv run --python 3.12 --env-file ../.env fastapi dev
```

### Frontend

In PowerShell:

```powershell
cd frontend
uv sync
$env:AGRIVIBE_BACKEND_MODE = "lesson2"
$env:AGRIVIBE_TIMEOUT = "180"
uv run --python 3.12 python app.py
```

Open http://localhost:7860.

Local development mode should not be used on a production
server.

## Automated Testing

Run the backend tests from the backend directory:

```bash
uv run --python 3.12 pytest -q
```

For code quality checks:

```bash
uvx ruff check src tests evals scripts
```

Run tests in the other services from their respective
directories:

```bash
cd frontend
uv run pytest
```

```bash
cd fieldsat
uv run pytest
```

## Golden Evaluations

Run the following commands from the backend directory.

### Smoke Evaluation

```bash
uv run --python 3.12 --env-file ../.env python -m evals.run_evals --set smoke --runs 2 --no-langfuse --no-pinecone
```

### Full Evaluation

```bash
uv run --python 3.12 --env-file ../.env python -m evals.run_evals --set full --runs 1 --no-langfuse --out full-results.json
```

The full evaluation requires a configured Pinecone
knowledge base.

### Quality Gate

After running the smoke evaluation:

```bash
uv run --python 3.12 python -m evals.gate
```

The real-model evaluations consume API credits.

## Recorded Local Test Results

| Evaluation | Result |
|---|---|
| Backend automated tests | 112/112 passed |
| Ruff linting | Passed |
| Full golden evaluation | 23/23 passed |
| Smoke evaluation | 19/20 passed |
| Local evaluation gate | Passed |

These results were obtained locally. Deployed acceptance
testing and successful remote CI execution are not yet
confirmed.

## Example Questions

### Clarification

- Should I spray?
- Minneriya
- Leaf blast

### Field Conditions

- Is my Minneriya field stressed?
- Will it rain today?

### General Knowledge

- What are the two paddy cultivation seasons?
- When is first top dressing due?

### Sinhala

- මම බෙහෙත් ඉසින්න ඕනෙද?
- මින්නේරිය
- කොළ පාළු රෝගය

## Production Deployment

The project is designed for server-based deployment on
AWS EC2 or an equivalent Linux virtual server using Docker
Compose.

Production requirements include:

- Only the frontend exposed publicly.
- SSH restricted to the administrator's IP address.
- Backend and FieldSat accessible internally.
- Secrets stored securely in the server's `.env` file.
- No development auto-reload.
- LANGFUSE_ENVIRONMENT=production.
- Frontend and any proxy timeouts of at least 180 seconds.
- Appropriate API and hosting cost controls.
- Removal of cloud resources after assessment.

Cloud deployment is currently pending.

## Documentation

- [Extension design and architecture](docs/extension.md)
- [Evaluation and quality assurance](docs/evaluation.md)
- [Deployment guide](docs/deployment.md)

## Known Limitations

- Farmer memory is stored in memory and is lost when the
  backend restarts.
- LLM classification and translation may vary between runs.
- Translation and classification introduce additional latency.
- Field-specific requests require a registered field.
- Satellite information cannot independently diagnose
  crop diseases.
