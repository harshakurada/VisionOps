# Decision log

## 1. Streamlit for the frontend (2026-12-15)
One language for the whole project, and webcam snapshots are built in. The cost is less control over design. React stays possible later because the backend is separate.

## 2. The app runs outside Claude Artifacts (2026-12-15)
Artifact pages cannot use the webcam or call an external API. Artifacts may still be used for shareable result pages.

## 3. pgvector instead of FAISS or ChromaDB (2026-12-15)
The backend shuts down when idle, so a separate vector index would have to be saved and reloaded. pgvector keeps text, embeddings and citations in one database.

## 4. A small custom agent loop instead of LangGraph (2026-12-15)
About six tools, a step limit and an approval pause are enough. A small loop is easier to test and explain.

## 5. No sample model metrics (2026-12-15)
Sample machines, inspections and incidents are shown with a banner and `SAMPLE` IDs. Accuracy scores are never sampled, because a made-up score could be mistaken for a research result. Those areas say "Not measured yet".

## 6. Model-backed buttons stay off until connected (2026-12-15)
In preview mode the app checks and previews images but gives no verdict. The sample data layer raises an error if any model action is called, and a test enforces this.

## 7. Frontend built before the backend (2026-12-15)
The approved plan put login, database and the API in Module 1. The frontend was built first instead, so those parts move to the next module. Sign-in and the API client are written and tested against simulated replies, not a real server.
