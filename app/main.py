from fastapi import FastAPI

app = FastAPI()


@app.get("/health")
async def health_check():
    return "Ok, funcionando a base da SCU"
