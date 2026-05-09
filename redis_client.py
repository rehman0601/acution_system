import fakeredis.aioredis as redis

# Fakeredis provides an in-memory Redis simulator that supports asyncio
redis_db = redis.FakeRedis(decode_responses=True)

# LUA Script for atomic bid validation
# KEYS[1] = auction_id
# ARGV[1] = user_id
# ARGV[2] = bid_amount
# Returns:
#   1 if bid is accepted
#   0 if bid is too low
#  -1 if auction doesn't exist or is closed
LUA_BID_SCRIPT = """
local auction_key = 'auction:' .. KEYS[1]
local current_highest = redis.call('HGET', auction_key, 'highest_bid')
local status = redis.call('HGET', auction_key, 'status')

if status ~= 'ACTIVE' then
    return -1
end

if not current_highest or tonumber(ARGV[2]) > tonumber(current_highest) then
    redis.call('HSET', auction_key, 'highest_bid', tonumber(ARGV[2]))
    redis.call('HSET', auction_key, 'highest_bidder', ARGV[1])
    return 1
else
    return 0
end
"""

async def register_auction(auction_id: str, base_price: float):
    """Register an auction in Redis to start accepting bids."""
    key = f"auction:{auction_id}"
    await redis_db.hset(key, mapping={
        "status": "ACTIVE",
        "highest_bid": base_price,
        "highest_bidder": ""
    })

async def close_auction(auction_id: str):
    """Mark an auction as closed in Redis."""
    key = f"auction:{auction_id}"
    await redis_db.hset(key, "status", "CLOSED")
    highest_bid = await redis_db.hget(key, "highest_bid")
    highest_bidder = await redis_db.hget(key, "highest_bidder")
    return highest_bid, highest_bidder

async def place_bid_atomic(auction_id: str, user_id: str, bid_amount: float) -> int:
    """
    Executes the Lua script atomically to prevent race conditions.
    """
    result = await redis_db.eval(LUA_BID_SCRIPT, 1, auction_id, user_id, bid_amount)
    return result
