"""Carousel Forge — API key auth."""
from fastapi import Depends, Header
from config import API_KEY


def verify_api_key(x_api_key: str = Header(None)):
    if x_api_key != API_KEY:
        from fastapi import HTTPException
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
    return x_api_key
