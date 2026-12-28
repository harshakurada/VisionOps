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

## 8. Database changes happen in SQL functions (2026-12-15)
Each write and its audit entry are saved together, so one can never exist without the other. The backend calls these functions through Supabase's REST interface, which avoids storing the database password anywhere.

## 9. The first account becomes the admin (2026-12-15)
This avoids a manual setup step. Sign-ups should be turned off before the first account is created. Later accounts start as operators.

## 10. Readable IDs (2026-12-15)
Records use IDs such as `INC-0001` because people read and say them. They are not secret: every request still needs a login.

## 11. Unbuilt features return a clear error (2026-12-15)
Inspection, document, assistant and agent actions answer "not built yet" (status 503) instead of a placeholder result.

## 12. Simpler tables than first designed (2026-12-15)
Incident history stores one readable sentence per event. Rules store `min_score` directly, because only one rule type exists. Assignees are plain names for now.

## 13. Research scope trimmed (2026-12-15)
Dropped the EfficientAD comparison and the VisA ablations to protect the 30-day schedule. PaDiM, PatchCore on both datasets, MVTec AD ablations, and the RAG and agent evaluations stay. Latency is still measured for PaDiM and PatchCore.

## 14. Datasets are prepared on Modal, not Kaggle (2026-12-15)
Both archives come straight from their publishers and are checked against known fingerprints. The images stay on a private Modal volume that training and the API can both read. Only records go in the database.

## 15. Our own validation split (2026-12-15)
Neither dataset ships one. We hold out 20% of each category's training images, chosen by a hash of the file contents so it never changes. It holds normal images only, so thresholds are never tuned on defects from the test set.

## 16. Whole image resized, no centre crop (2026-12-15)
Many papers resize and then crop the centre. A crop can remove a defect at the edge, so we resize the whole image to 256 x 256. Results may therefore differ slightly from published ones.

## 17. PatchCore live, PaDiM as baseline, AnomalyCLIP studied only (2026-12-16)
PatchCore is the base paper's method and needs only the normal images we already have. AnomalyCLIP needs none, but its authors report lower accuracy for it than for PatchCore on both datasets. See [vision-model.md](vision-model.md).

## 18. The model runs in its own service (2026-12-16)
PyTorch makes a server slow to start. Keeping it apart from the API means only inspections wait for it.

## 19. Models are fitted on Modal, not Kaggle (2026-12-16)
The images are already there, and neither method needs a GPU. Fitting and live inspection use the same image and library versions.

## 20. Thresholds come from normal images only (2026-12-16)
Tuning a threshold on test images gives a better F1 that a factory could never reach. We accept the lower, honest number and report the tuned one separately as `image_f1_best`.

## 21. Photos and heatmaps stay on a private Modal volume (2026-12-16)
The architecture planned Supabase storage. The volume needs no extra key or setup and leaves the 1 GB Supabase limit for manuals. Pictures are only served to signed-in users.

## 22. Models are fitted on GitHub's machines, replacing decision 19 (2026-12-16)
Modal disabled our workspace during the first fitting run, and the project has no budget. GitHub's standard machines are free for public repositories and have 4 CPUs and 16 GB of memory. Each one downloads the dataset and checks its fingerprint, as before. MVTec's server refuses GitHub's machines, so MVTec AD comes from a public Hugging Face copy with the identical fingerprint. Library versions still match the live app.

## 23. The backend runs inside the Streamlit app, replacing decisions 14, 18 and 21 (2026-12-16)
Our Modal account gets $1 of free compute a month, not the $30 we planned with, and shuts off when it is used up. Hugging Face now charges for Docker Spaces. Streamlit allows up to 2.7 GB of memory, which is enough for both parts.

- FastAPI is still the only way to the data and still checks every token and role. It listens only inside the app's own machine.
- The Supabase secret key moves to Streamlit's secrets. It stays on the server. The cost is that screens and backend now share one machine, so a break-in to one would reach the other.
- Models and dataset previews come from a GitHub release and are checked against fingerprints kept in the code.
- Inspected photos go to a private Supabase bucket, because the app's own disk is wiped when it restarts.
- `VISIONOPS_API_URL` still works, so the backend can move to its own server later without code changes.

## 24. Videos are sampled and checked in the background (2026-12-17)
A free two-core server cannot check every frame. One worker thread handles one video at a time and saves each result at once. A job queue service would add an account and cost, for no gain at this size.

## 25. Replay videos made from test images (2026-12-17)
We found no free factory footage of the products our models know. Joining public test images gives videos whose right answer is known at every moment. They are always labelled as replays.

## 26. One incident per video (2026-12-17)
An incident for every flagged frame would flood the list. One incident names every event that met the user's conditions. The user sets those conditions before starting, so no separate approval is needed.

## 27. Our own camera component (2026-12-17)
Streamlit's built-in camera takes single snapshots. Ours (`frontend/visionops/camera.js`) adds start, pause and stop. It sends the next frame only after the last answer, so delays cannot build up.


## 28. The embedding model runs without PyTorch (2026-12-18)
onnxruntime runs the publisher's own ONNX file of bge-small. It needs less memory than a second PyTorch model and no extra framework. The file's fingerprint is kept in `backend/models.json`.

## 29. Passages never cross a page (2026-12-18)
A sentence cut by a page break may be found less well, but every page reference is exact. For a maintenance manual that matters more.

## 30. Answers are lists of checked statements (2026-12-18)
Asking a language model to cite its sources is not enough, because it can cite wrongly. It has to reply with statements that name their sources. Our code removes those without a real source, or with a number the source does not contain. See [knowledge.md](knowledge.md).

## 31. Machine records are sources too (2026-12-18)
"Why was this machine flagged?" cannot be answered from a manual. Inspections and incidents are written out as text by our code and cited like a passage, so the same checks apply.

## 32. PDFs are not kept (2026-12-18)
Only the text is needed for searching, and Supabase's free plan has 1 GB for files. If the way of splitting changes, manuals have to be added again.

## 33. The agent works on one incident (2026-12-18)
Free-text goals were in the first design. An incident is a clearer start: it names a machine and often an inspection, so the first steps and the checks are the same every time. See [agent.md](agent.md).

## 34. Rules for what must happen, the model for what needs judgement (2026-12-18)
Reading the inspection and the history is always right, so code does it. The model chooses the searches, when to stop, and whether a ticket fits. This is easier to trust and uses fewer of the free language model calls. Decision 4, no LangGraph, still holds.

## 35. A ticket is approved work on an incident (2026-12-18)
It has no status of its own. The incident's status already says whether work is scheduled, in progress or done, and two statuses could disagree.

## 36. A person confirms a photo before it becomes an incident (2026-12-21)
The model raises false alarms, so its flag alone is not a verified detection. One click confirms it, and the rest is automatic. See [workflow.md](workflow.md).

## 37. Priority comes from rules, not from the language model (2026-12-21)
Fixed rules give the same answer every time and can be explained to a supervisor. In Module 6 the model chose the priority.

## 38. The database owns the workflow (2026-12-21)
One function changes the status and refuses every step that is not allowed. The ticket still has no status of its own, as in decision 35.

## 39. Operators only see their own inspections (2026-12-21)
Before, every signed-in user could open every photo. Incidents and tickets stay shared, because a team works on them. See [security.md](security.md).

## 40. The database writes the anomalies table (2026-12-21)
A trigger copies the regions or moments when a result is saved. The backend cannot forget it, and an inspection and its anomalies cannot disagree.

## 41. Analytics are counted from records, and missing rates stay empty (2026-12-28)
The backend sends the records and the page counts them, so every number can be traced to rows in the CSV files. A rate without records shows "-", never 0% or 100%. Operators' inspection numbers cover only their own inspections, as in decision 39.

## 42. The system check uses each service for real (2026-12-28)
A page that only says "connected" proves little. The check saves and reads a picture, repeats a published inspection, ranks two sentences, and gets a reply from Groq. It runs when an admin clicks, to save the free limits.

## 43. Backups leave out conversations and photos (2026-12-28)
Conversations are promised to be private, even from admins. Photos could be too large for the small server to pack. Both limits are written in the backup's own README.
