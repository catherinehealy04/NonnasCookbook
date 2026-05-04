#!/usr/bin/env bash
# Pulls required Ollama models before U2/U3 workers start.
# Called by the ollama-init service (profiles: [with-ollama]).
# Reads model names from env vars injected by Compose (env_file: .env).
# Exits non-zero if any pull fails — blocks workers via depends_on condition.
set -euo pipefail

# Ollama server address inside the data-net Docker network.
OLLAMA_HOST="${OLLAMA_HOST:-http://ollama:11434}"
export OLLAMA_HOST

pull_model() {
  local model="$1"
  echo "==> pulling model: ${model}"
  ollama pull "${model}"
  echo "==> ready: ${model}"
}

pull_model "${EXTRACTION_LLM_MODEL:-llama3:8b}"
pull_model "${PLAN_LLM_MODEL:-llama3:8b}"
pull_model "${EMBEDDING_MODEL:-nomic-embed-text}"

echo "==> all models ready"
