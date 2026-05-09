import asyncio
import websockets
import json
import uvicorn
import multiprocessing
import time
import sys
import urllib.request
import urllib.error

def run_server():
    uvicorn.run("main:app", host="127.0.0.1", port=8000, log_level="error")

def post_json(url, data):
    req = urllib.request.Request(url, data=json.dumps(data).encode('utf-8'), headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, json.loads(res.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())

def get_json(url):
    req = urllib.request.Request(url)
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, json.loads(res.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())

async def run_tests():
    print("Running integration tests...")
    base_url = "http://127.0.0.1:8000"
    
    # 1. Create User 1
    status, user1 = post_json(f"{base_url}/users", {"name": "Alice", "email": "alice@example.com"})
    assert status == 200, f"Failed to create user: {user1}"
    print(f"Created User 1: {user1['id']}")

    # 2. Create User 2
    status, user2 = post_json(f"{base_url}/users", {"name": "Bob", "email": "bob@example.com"})
    assert status == 200, f"Failed to create user: {user2}"
    print(f"Created User 2: {user2['id']}")

    # 3. Create Auction
    status, auction = post_json(f"{base_url}/auctions", {"title": "Test Item", "base_price": 100.0, "duration_minutes": 60})
    assert status == 200, f"Failed to create auction: {auction}"
    auction_id = auction['id']
    print(f"Created Auction: {auction_id} with base price 100.0")

    # 4. Get Auction
    status, auction_details = get_json(f"{base_url}/auctions/{auction_id}")
    assert status == 200
    assert auction_details['current_highest_bid'] == 100.0
    print("Fetched auction details successfully.")

    # 5. Connect WebSocket and place bids
    ws_uri = f"ws://127.0.0.1:8000/ws/auctions/{auction_id}/stream"
    try:
        async with websockets.connect(ws_uri) as ws:
            print("WebSocket connected.")
            
            # Place bid via HTTP
            status, res = post_json(f"{base_url}/auctions/{auction_id}/bids", {"user_id": user1['id'], "bid_amount": 150.0})
            assert status == 200, f"Bid failed: {res}"
            print("Placed bid 150.0 by User 1")

            # Receive WS event
            msg = await asyncio.wait_for(ws.recv(), timeout=2.0)
            event = json.loads(msg)
            assert event['event'] == 'NEW_HIGHEST_BID'
            assert event['bid_amount'] == 150.0
            assert event['user_id'] == user1['id']
            print("WebSocket received bid update successfully.")

            # Try to place a lower bid
            status, res = post_json(f"{base_url}/auctions/{auction_id}/bids", {"user_id": user2['id'], "bid_amount": 120.0})
            assert status == 400
            print("Rejected lower bid 120.0 correctly.")

            # Place a higher bid
            status, res = post_json(f"{base_url}/auctions/{auction_id}/bids", {"user_id": user2['id'], "bid_amount": 200.0})
            assert status == 200
            print("Placed bid 200.0 by User 2")

            # Receive WS event
            msg = await asyncio.wait_for(ws.recv(), timeout=2.0)
            event = json.loads(msg)
            assert event['bid_amount'] == 200.0
            print("WebSocket received second bid update successfully.")

            # Fetch auction again
            status, auction_details = get_json(f"{base_url}/auctions/{auction_id}")
            assert status == 200
            assert auction_details['current_highest_bid'] == 200.0
            print("Fetched updated auction details successfully.")

    except Exception as e:
        print(f"WebSocket test failed: {e}")
        raise e

    print("All tests passed successfully!")

if __name__ == "__main__":
    server_process = multiprocessing.Process(target=run_server)
    server_process.start()
    time.sleep(2) # wait for server to start
    try:
        asyncio.run(run_tests())
    except Exception as e:
        print(f"Tests failed: {e}")
        sys.exit(1)
    finally:
        server_process.terminate()
        server_process.join()
