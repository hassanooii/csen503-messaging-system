# core.py - the server core (Mohamed's part)
from fastapi import FastAPI

app = FastAPI()

@app.get("/")
def home():
    return {"status": "server is running"}