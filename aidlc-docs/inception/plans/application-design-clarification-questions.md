# Application Design — Clarification Questions

There is a contradiction between Q6 and Q7 of the application design plan that must be resolved before I can produce a coherent design.

## The Contradiction

- **Q6 answer**: **C — Custom-trained from scratch** (train a model specifically for recipe extraction)
- **Q7 answer**: **A — Local Ollama instance** (Ollama runs pre-trained open-source models like Llama 3, Mistral)

These two answers are incompatible:
- "Custom-trained from scratch" means starting from randomly initialised model weights and training a new neural network on a recipe dataset. This requires a large labelled training set, ML engineering expertise, GPU compute time measured in days/weeks, and an inference runtime tailored to that custom architecture.
- Ollama is specifically a runtime for **pre-trained, off-the-shelf** open-source LLMs (Llama, Mistral, Phi, etc.). It is not a training framework, and it is not designed to host arbitrary from-scratch architectures.

I want to flag this honestly: training a model from scratch is a multi-month research-grade undertaking on its own. For a personal project being built by a single person, it is almost never the right call — even at large companies, the standard playbook for "custom AI" is to start from an open-source base model and adapt it. I want to make sure you know that before locking it in.

---

## Clarification Question

What do you actually want for the AI approach? Pick the option that best matches your goal.

A) **Run an open-source pre-trained LLM via Ollama, no further training** — pull Llama 3 or Mistral, prompt it well for recipe extraction and meal planning. The "custom" part is the prompting, glue code, and the AI being fully self-hosted (no third-party APIs). *(Most pragmatic for personal-project MVP — gets you working AI in days, not months)*

B) **Fine-tune an open-source base model** — start with Llama 3 or Mistral as the base, then fine-tune it on a hand-curated recipe dataset for better extraction accuracy. Run the fine-tuned model via Ollama (Ollama supports custom models in GGUF format). *(Realistic if you want a "your own model" feel — adds maybe 1–4 weeks of work to build a training set and run fine-tuning)*

C) **Hybrid pipeline (Tesseract OCR + classical ML for classification + open-source LLM for extraction structure)** — different tools for different sub-tasks; smaller and more transparent than one big LLM. The classification model is small and could plausibly be trained from scratch on your recipe data. *(Good middle ground — some custom training, mostly using existing tools)*

D) **Genuinely train a model from scratch** — I understand this is many months of work, requires building or sourcing a large training dataset, requires ML expertise, and means I won't have a working AI for a long time. I want to do it anyway. *(I'll need to remove Ollama from the design and replace it with a custom inference service.)*

X) Other (please describe after [Answer]: tag below)

[Answer]: C with fine-tuning included (hybrid pipeline: Tesseract OCR + custom-trained multi-label classifier from scratch for categories + fine-tuned open-source LLM for extraction structure + RAG-based meal planning agent using the same fine-tuned LLM). Resolved 2026-05-02 — chosen for portfolio strength (demonstrates classical ML, fine-tuning, RAG, evaluation).

---

## Follow-up: Hosting Plan

Whichever option you choose above, the hosting plan stays the same as Q7-A: a local model-serving container (Ollama for A/B/C, custom inference container for D) running alongside the app via Docker Compose during MVP.

Once you answer this clarification, I'll generate the application design artifacts.
