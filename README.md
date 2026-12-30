# Auto Editor AI Cloud Edition (Render Free prototype)

This package deploys an authenticated HTTP API around the Auto-Editor CLI. It is a cloud prototype, not yet a ChatGPT-connected remote MCP server.

## Deploy on Render Free

1. Create a GitHub repository and upload the contents of this folder (including `Dockerfile` and `render.yaml`).
2. In Render, choose **New > Blueprint**, connect the repository, and deploy the `auto-editor-ai-cloud` service.
3. In the service's Environment page, copy the generated `API_TOKEN` and keep it private. Do not put it in public code or chat.
4. Wait for the build, then open `https://YOUR-SERVICE.onrender.com/health`. Confirm `auto_editor_installed` is `true`.
5. API docs are at `/docs`.

## API

All job endpoints require `Authorization: Bearer YOUR_API_TOKEN`.

- `GET /health` — public health check.
- `POST /jobs` — multipart form with `file`, optional `method=audio|motion`, `threshold=0.04`, `margin=0.2sec`, and optional `export`.
- `GET /jobs/{job_id}` — poll status.
- `GET /jobs/{job_id}/download` — download completed output.

Example upload using curl:

```bash
curl -X POST "https://YOUR-SERVICE.onrender.com/jobs" \
  -H "Authorization: Bearer YOUR_API_TOKEN" \
  -F "file=@video.mp4" -F "method=audio" -F "threshold=0.04" -F "margin=0.2sec"
```

## Free-tier limitations

- Render Free web services sleep after 15 minutes without inbound traffic and may restart.
- Local filesystem is ephemeral; uploads and results are temporary and may disappear after restart/spin-down.
- Background workers and persistent disks are not available on the free compute tier. This prototype runs a job in a background thread inside the web service; a restart can interrupt processing and job metadata is memory-only.
- Default upload limit is 200 MB; processing timeout is 20 minutes. Change `MAX_UPLOAD_MB` and `PROCESS_TIMEOUT_SECONDS` in environment settings if appropriate, but platform limits still apply.
- Do not use for confidential media or production workloads. Download results promptly.

## Important ChatGPT connection status

This package provides a deployable REST API only. It does **not** create a live ChatGPT cloud connector or remote MCP endpoint by itself. ChatGPT integration requires a supported remote MCP hosting/registration path and a deployed HTTPS endpoint. No endpoint has been created yet because deployment requires the user's Render account and repository authorization.

## Upstream source

The supplied Auto-Editor source snapshot identifies itself as Unlicense/public-domain source and documents audio/motion edits and export formats. This Docker image installs the published `auto-editor` CLI package; it does not compile the uploaded Nim source tree.
