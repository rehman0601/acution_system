import asyncio
import websockets

async def test_websocket(auction_id: str):
    uri = f"ws://localhost:8000/ws/auctions/{auction_id}/stream"
    print(f"Connecting to {uri} ...")
    try:
        async with websockets.connect(uri) as websocket:
            print("Successfully connected!")
            
            # Wait for messages
            while True:
                message = await websocket.recv()
                print(f"Received message: {message}")
    except websockets.exceptions.ConnectionClosed:
        print("Connection closed.")
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    # Replace 'test_id' with an actual auction_id from your database
    asyncio.run(test_websocket("test_id"))
