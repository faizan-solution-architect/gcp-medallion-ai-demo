# ADR 004: Gemini API (AI Studio free tier) instead of Vertex AI

**Decision.** The AI step and chatbot call Gemini with an AI Studio API key
from a separate project that has no billing account.

**Why.** The demo must cost $0 after the GCP trial ends. Vertex AI and
BigQuery AI functions bill the main project. A key from an unbilled project
stays on the free tier and cannot generate charges; the trade-off is lower
rate limits and that free-tier prompts may be used to improve Google products,
so only synthetic or public data is ever sent. In a client project, switch the
client to Vertex AI (same SDK, `vertexai=True`) for data-protection terms.
