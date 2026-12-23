import os


def main() -> None:
    import uvicorn

    uvicorn.run("anton_api.main:create_app", factory=True,
                host=os.environ.get("ANTON_HOST", "127.0.0.1"),
                port=int(os.environ.get("ANTON_PORT", "8000")))


if __name__ == "__main__":
    main()
