from fastapi import FastAPI, HTTPException
import random
import string

app = FastAPI()

@app.get("/")
def generate_password(length: int = 12):
    if length < 6:
        raise HTTPException(status_code=400,
                        detail="Minimum password length"
                               + "6 characters")

    chars = string.ascii_letters + string.digits + string.punctuation
    password = "".join(random.choice (chars) for _ in range(length))
    return {"password": password}