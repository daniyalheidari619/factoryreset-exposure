# Exposure — stage 1

Python 3.12, standard library only; no packages are installed.

Build and start (from this folder):

```
docker build -t exposure-stage1 .
docker run --rm -p 8080:8080 -e PORT=8080 exposure-stage1
```

`GET /health` answers `200` once the service is ready. State is kept under `/data` inside the
container (journal and snapshot, synced to disk before each response), so it survives
`docker restart` and `kill -9`.

Run the unit tests (no Docker needed): `python3 -m unittest discover -s tests` from this folder.
