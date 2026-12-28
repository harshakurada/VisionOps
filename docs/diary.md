# Project diary

## 2026-12-15: Module 0, architecture
- Designed the system, database, API and deployment. See architecture.md.
- Checked hosting limits in official docs. Groq's page lists about 100 requests a day, much lower than third-party guides claim, so evaluation must be spread over days.

## 2026-12-15: Module 1, frontend
- Built 12 Streamlit screens with shared components, charts, and light and dark themes.
- Added a sample data layer and an API client that offer the same functions, so screens do not change when the backend arrives.
- Tested every screen in four states, the main actions, sign-in and API error handling.
- Checked screenshots at desktop size in light and dark, and at phone size. Fixed a wrapped dashboard tile, cut-off labels, thick bars and a chart label that crossed the data.
- The webcam was tested with a simulated camera only. A real camera still needs a check.
- Not tested: a real backend, a real Supabase sign-in, video playback, and Streamlit Community Cloud.

## 2026-12-15: Module 2, backend, database and login
- Wrote the database (18 tables), the FastAPI backend and automatic deployment to Modal.
- Added an "Add machine" option to the app, because a new database starts empty.
- Tested the API in GitHub Actions against real Postgres and PostgREST: login tokens, roles, every write, audit protection and blocked direct access.
- Those tests imitate Supabase's accounts and gateway. The real project is checked after setup.

## 2026-12-15: Module 2, datasets
- The user's module list differs from the original plan: this dataset module comes before model training.
- The old MVTec download link is dead. The official site now uses mvtec-datasets.com.
- Wrote the pipeline, database table, API, Datasets page, preprocessing and tests.
- Tests use tiny generated pictures. The real images are checked by the pipeline itself, which writes dataset-report.md.
- Result: both archives matched their fingerprints and published totals. All 16,175 images and 2,458 masks opened, with no size mismatches, empty masks or byte-identical copies.
- VisA defects are very small: the median one covers 0.19% of the image, against 1.54% in MVTec AD. At 256 pixels the smallest shrink to a pixel or two, so resolution is worth testing in the ablation.
- The tests caught a paging error before deployment: asking past the last page failed instead of returning an empty list.

## 2026-12-16: Module 3, anomaly detection
- Built PatchCore (the base paper's method) and the PaDiM baseline, with metrics, heatmaps and live inspection. AnomalyCLIP was studied but not run.
- The first fitting run failed: it used up the $1 of free monthly credit on our Modal account, and Modal switched the backend off too. The plan had wrongly assumed $30.
- Moved fitting to GitHub's free machines. MVTec's server refused them, so MVTec AD comes from a public copy with the identical fingerprint.
- Measured image AUROC: PatchCore 98.1 on MVTec AD and 91.3 on VisA, PaDiM 90.3 and 83.7. Weakest categories for PatchCore: macaroni2 (64.1) and capsules (73.1), both with tiny defects.
- Moved the backend into the Streamlit app, with models in a GitHub release and photos in Supabase storage.

## 2026-12-17: Module 4, video and webcam
- Built recorded-video inspection, replay videos, automatic incidents and a live camera page.
- Made 27 replay videos and measured them: see [video-report.md](video-report.md).
- The tests caught two mistakes: damaged videos caused an unclear error, and an internal file name was sent to the browser.
- Checked in Chrome with a simulated camera: start, pause, resume, stop, refused permission, server error and lost connection.
- Not tested: a real camera, and speed on Streamlit's free server.

## 2026-12-18: Module 5, manuals and the assistant
- Built PDF upload, passages, embeddings, search by meaning, and an assistant whose every statement is checked against its source.
- Measured the search on 40 questions about three public manuals: the right page was in the first 5 results for 88%, against 52% for keyword search. See [search-report.md](search-report.md).
- The tests caught two mistakes: a page with one short instruction was dropped, and the newest version of a library had removed functions we used.
- The Llama models we had planned on Groq were shut down in August 2026, so the assistant uses gpt-oss.
- Not tested: real answers from Groq, which need a key.

## 2026-12-18: Module 6, the investigation agent
- Built an agent that reads the inspection, history and manuals, writes a checked report, and asks a person before a ticket is created.
- The database itself refuses a ticket without an approval.
- Tested with a stand-in for the language model that also misbehaves: forbidden tools, endless searches, invented advice, outages.
- Not tested: the real language model. Its choices and reports still have to be measured.

## 2026-12-21: Module 7, the maintenance workflow
- Built the eight statuses, confirming a detection, priority rules, a simulated technician directory, assignment, notifications and resolution.
- Automation rules could be saved since Module 2, but nothing ran them. Now they start the agent.
- The upgrade gives older incidents their new status. The tests check this with records from before the upgrade.
- Not tested: the agent with the real language model.

## 2026-12-21: Module 8, backend and database review
- Checked every requirement against the code. Most existed since Modules 1 and 2.
- Found and fixed: operators could open each other's inspection photos, and the dashboard showed audit entries to people who may not read the audit log.
- Added the anomalies table, user accounts in the app, and tests that every endpoint checks the role and is documented.

## 2026-12-28: Module 9, analytics dashboard
- Rebuilt Analytics and Research with six tabs: inspections, maintenance, the agent and automation, models, explainability, and a report to download.
- Every chart says whether its numbers are measured or illustrative, and how many records they come from.
- Found and fixed while testing: Supabase sends at most 1000 rows at a time without a warning, so long ranges would have been counted too low.
- Not tested: a range with thousands of records on the real Supabase project.

## 2026-12-28: Module 10, integration and deployment
- Checked each part of the system: the screens, API, vision, search, agent, automation and storage were already connected.
- Added a system check that really uses each service on the live site, a backup with a tested restore, and one test that follows a defect from photo to resolved incident.
- Wrote the deployment guide with the recovery plan and limits.
- Not done yet: the test of the live application. Its results go into deployment.md.
