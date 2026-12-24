"""
TCP relay that can make the network VANISH like a phone losing signal: while the flag file exists, bytes are neither
read nor forwarded and nothing is closed (no FIN, no RST) - so neither side is told.  Browser offline emulation does
not do this to an open WebSocket, which is why this exists.

  python blackhole_proxy.py 7872 127.0.0.1:7871 /path/to/flag      # touch flag = signal gone; rm flag = back
"""
import asyncio, os, sys

LISTEN, TARGET, FLAG = int(sys.argv[1]), sys.argv[2], sys.argv[3]
HOST, PORT = TARGET.split(":")


async def pipe(r, w):
    try:
        while True:
            while os.path.exists(FLAG):                  # signal lost: hold everything, tell nobody
                await asyncio.sleep(0.1)
            data = await r.read(65536)
            if not data:
                break
            while os.path.exists(FLAG):
                await asyncio.sleep(0.1)
            w.write(data)
            await w.drain()
    except Exception:
        pass
    finally:
        try:
            w.close()
        except Exception:
            pass


async def handle(cr, cw):
    try:
        sr, sw = await asyncio.open_connection(HOST, int(PORT))
    except Exception:
        cw.close()
        return
    await asyncio.gather(pipe(cr, sw), pipe(sr, cw))


async def main():
    srv = await asyncio.start_server(handle, "127.0.0.1", LISTEN)
    async with srv:
        await srv.serve_forever()


asyncio.run(main())
