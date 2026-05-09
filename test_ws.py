import asyncio
import websockets

async def test():
    uri = "ws://localhost:8000/ws/auctions/123/stream"
    try:
        async with websockets.connect(uri) as websocket:
            print("Connected!")
    except Exception as e:
        print(f"Error: {e}")

asyncio.run(test())
