from fastapi import FastAPI

app = FastAPI(title="Why:Point API")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
