/**
 * Frontend Environment Configuration for Smart Resume AI Builder
 *
 * - Local Development (Live Server :5500, Vite :5173, file://, or Flask :5000):
 *   Leave PRODUCTION_API_URL as "" (empty string). The app automatically detects
 *   http://localhost:5000 / http://127.0.0.1:5000 locally, or same-origin "" on :5000.
 *
 * - Split Production Deployment (e.g. frontend on Vercel/Netlify, backend on Render):
 *   Set PRODUCTION_API_URL to your Render HTTPS URL (no trailing slash), e.g.:
 *   PRODUCTION_API_URL: "https://smart-resume-ai-backend.onrender.com"
 *
 * - Combined Deployment (frontend served directly by Flask/Render):
 *   Leave PRODUCTION_API_URL as "" so API requests use same-origin relative paths (/api/...).
 */
window.__SMART_RESUME_CONFIG__ = {
  PRODUCTION_API_URL: "https://modified-project-repo.onrender.com"
};

if (
  typeof window !== "undefined" &&
  window.__SMART_RESUME_CONFIG__.PRODUCTION_API_URL &&
  !window.__SMART_RESUME_API_BASE__ &&
  window.location.port !== "5000" &&
  window.location.hostname !== "modified-project-repo.onrender.com"
) {
  window.__SMART_RESUME_API_BASE__ = window.__SMART_RESUME_CONFIG__.PRODUCTION_API_URL;
}
