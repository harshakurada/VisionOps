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
