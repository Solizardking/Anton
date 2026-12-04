import os


def main() -> None:
    import uvicorn

    uvicorn.run("aristotle_api.main:create_app", factory=True,
                host=os.environ.get("ARISTOTLE_APP_HOST", "127.0.0.1"),
                port=int(os.environ.get("ARISTOTLE_APP_PORT", "8000")))


if __name__ == "__main__":
    main()
