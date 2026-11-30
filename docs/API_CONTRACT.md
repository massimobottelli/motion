# API_CONTRACT.md

# REST API Contract

Base URL:

`http://localhost:8000`

## 1. Health check

### GET /api/health

Response:

```json
{
  "status": "ok",
  "model_available": true
}
```

## 2. Create processing job

### POST /api/jobs

Content type:

`multipart/form-data`

Field:

`file`: uploaded video.

Response:

```json
{
  "job_id": "uuid",
  "status": "queued"
}
```

Possible errors:

- 400: unsupported file type.
- 413: file too large.
- 503: processing model unavailable.

## 3. Get job status

### GET /api/jobs/{job_id}

Response:

```json
{
  "job_id": "uuid",
  "status": "processing",
  "progress": 45,
  "message": "Analyzing video frames"
}
```

Allowed states:

- queued
- processing
- completed
- failed

Progress:
- Integer.
- Minimum 0.
- Maximum 100.
- Monotonically increasing.

## 4. Retrieve animation result

### GET /api/jobs/{job_id}/result

Available only when job status is completed.

Response:

```json
{
  "fps": 30,
  "sourceFps": 30,
  "frameCount": 300,
  "duration": 9.97,
  "jointNames": [],
  "bones": [],
  "coordinateSystem": "x-right,y-up,z-depth",
  "frames": []
}
```

Each frame may also carry an optional `landmarks2d` field:
`[[x, y, visibility], ...]` image-space triples (origin top-left,
x right, y down, values in [0, 1]) used by the frontend to draw the
skeleton overlay on the original video preview. See
`docs/DATA_MODEL.md` §5.1 for the full convention.

## 5. Error response

Expected error structure:

```json
{
  "detail": "Human-readable error message"
}
```

## 6. API evolution rules

- Do not silently rename fields.
- Maintain backward compatibility when possible.
- Introduce schema versions when the animation format changes incompatibly.
- Validate responses using explicit backend schemas.
- Generate or maintain matching TypeScript types.

## 7. Future endpoints

Potential future additions:

- GET /api/jobs
- DELETE /api/jobs/{job_id}
- GET /api/jobs/{job_id}/video
- POST /api/jobs/{job_id}/retry
- GET /api/jobs/{job_id}/metadata

These endpoints are not part of the current MVP.

