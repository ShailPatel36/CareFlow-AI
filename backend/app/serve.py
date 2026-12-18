"""Development entrypoint: `python -m app.serve [--reload]`.

Why not plain `uvicorn app.main:app`? On Windows, uvicorn (without --reload) runs on the
Proactor event loop, which psycopg's async mode (used by the LangGraph Postgres checkpointer)
does not support. This runs the server on a Selector loop everywhere. Linux/Docker is unaffected.
"""

import asyncio
import sys

import uvicorn


def main() -> None:
    reload = "--reload" in sys.argv
    port = 8000
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    if reload:
        # Reload mode runs the app in a subprocess, where uvicorn already picks a Selector loop.
        uvicorn.run("app.main:app", host="127.0.0.1", port=port, reload=True)
        return
    config = uvicorn.Config("app.main:app", host="127.0.0.1", port=port)
    asyncio.run(uvicorn.Server(config).serve(), loop_factory=asyncio.SelectorEventLoop)


if __name__ == "__main__":
    main()
