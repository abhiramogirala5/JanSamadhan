"""Private, local FastAPI interface. Run a single worker per GPU."""
import os
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import Annotated

import torch
from fastapi import FastAPI, Request
from pydantic import BaseModel, Field, StringConstraints

from models import E5, MAX_CHARS, ROOT, Pipeline, similarities

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_CHARS)]
Batch = Annotated[list[Text], Field(min_length=1, max_length=32)]
inference = Lock()


class Complaint(BaseModel):
    text: Text


class BatchRequest(BaseModel):
    texts: Batch


class Comparison(Complaint):
    candidates: Batch


@asynccontextmanager
async def lifespan(app):
    device = os.getenv("TEXT_DEVICE", "cuda" if torch.cuda.is_available() else "cpu")
    directory = Path(os.getenv("TEXT_ARTIFACTS", ROOT / "artifacts"))
    app.state.pipeline = Pipeline(directory, device)
    yield


app = FastAPI(title="JanSamadhan Text Intelligence", lifespan=lifespan)


@app.get("/health")
def health(request: Request):
    pipeline = request.app.state.pipeline
    return {"status": "ready", "device": pipeline.indic.device,
            "epochs": pipeline.metadata["epochs"], "models": pipeline.metadata["revisions"]}


@app.post("/classify")
def classify(body: Complaint, request: Request):
    with inference:
        return request.app.state.pipeline.classify(body.text)


@app.post("/embed")
def embed(body: BatchRequest, request: Request):
    with inference:
        vectors = request.app.state.pipeline.semantic.encode(body.texts)
        return {"model": E5, "dimension": vectors.shape[1], "embeddings": vectors.tolist()}


@app.post("/similarity")
def similarity(body: Comparison, request: Request):
    with inference:
        scores = similarities(request.app.state.pipeline.semantic, body.text, body.candidates)
        return {"scores": scores, "best_index": scores.index(max(scores))}
